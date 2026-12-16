"""Transparent bottleneck scoring.

Each metric is min-max normalised ACROSS the activities of the analysed process, multiplied by a
configurable weight and summed to 0-100. The score is a relative ranking within one process.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_WEIGHTS = {
    "median_wait_h": 0.20, "p95_wait_h": 0.15, "median_duration_h": 0.10, "avg_queue": 0.15, "utilisation": 0.10,
    "rework_rate": 0.10, "sla_violation_rate": 0.05, "frequency": 0.05, "critical_share": 0.10,
}
LABELS = {
    "median_wait_h": "Median waiting time (h)", "p95_wait_h": "95th percentile waiting time (h)",
    "median_duration_h": "Median processing duration (h)", "avg_queue": "Average queue length (cases)",
    "utilisation": "Resource utilisation", "rework_rate": "Rework share of events",
    "sla_violation_rate": "SLA breach rate of cases passing through", "frequency": "Events per case",
    "critical_share": "Share of cases where this is the largest time contributor",
}
HIGH, MEDIUM, MIN_EVENTS = 60.0, 35.0, 10


def resource_load(d: pd.DataFrame, span_days: float, hours_per_day: float = 8.0, days_per_week: float = 5.0) -> dict:
    """Busy vs. assumed available hours per employee (or resource when employee_id is absent)."""
    col = next((c for c in ("employee_id", "resource_id") if c in d and d[c].notna().any()), None)
    if col is None:
        return dict(available=False)
    per_head = span_days * days_per_week / 7.0 * hours_per_day
    busy = d.dropna(subset=[col]).groupby(col)["duration_h"].sum()
    out = dict(available=True, basis=col, available_hours_per_resource=per_head,
               utilisation={k: float(v / per_head) for k, v in busy.items()}, departments=[])
    if "department" in d and d["department"].notna().any():
        for name, x in d.dropna(subset=["department", col]).groupby("department"):
            heads, hrs = int(x[col].nunique()), float(x["duration_h"].sum())
            out["departments"].append(dict(department=name, headcount=heads, busy_h=hrs, capacity_h=heads * per_head,
                                           utilisation=hrs / (heads * per_head)))
    return out


def analyse(d: pd.DataFrame, cases: pd.DataFrame, weights: dict | None = None, hours_per_day: float = 8.0) -> dict:
    w = {**DEFAULT_WEIGHTS, **{k: float(v) for k, v in (weights or {}).items() if k in DEFAULT_WEIGHTS}}
    if any(v < 0 or not np.isfinite(v) for v in w.values()) or sum(w.values()) <= 0:
        raise ValueError("Bottleneck weights must be non-negative and sum to more than zero.")
    span_h = max(cases["end_h"].max() - cases["start_h"].min(), 1.0)
    load = resource_load(d, span_h / 24, hours_per_day)

    # The activity with the largest wait + non-overlapping active time dominates its case.
    contrib = (d["wait_h"] + d["active_h"]).groupby([d["case_id"], d["activity"]]).sum()
    dominant = contrib.groupby(level=0).idxmax().map(lambda t: t[1]).value_counts()

    violated = None
    if "sla_violated" in cases and cases["sla_violated"].notna().any():
        violated = cases["sla_violated"].dropna().astype(bool)

    rows = []
    for a, x in d.groupby("activity"):
        case_ids = x["case_id"].unique()
        util = None
        if load["available"]:
            ids = x[load["basis"]].dropna()
            if len(ids):
                util = float(np.mean([load["utilisation"][r] for r in ids.unique()]))
        sla_rate = None
        if violated is not None:
            v = violated.reindex(case_ids).dropna()
            sla_rate = float(v.astype(bool).mean()) if len(v) else None
        rows.append(dict(
            activity=a, events=int(len(x)), department=x["department"].mode().iat[0]
            if "department" in x and x["department"].notna().any() else None,
            median_wait_h=float(x["wait_h"].median()), p95_wait_h=float(x["wait_h"].quantile(0.95)),
            total_wait_h=float(x["wait_h"].sum()), median_duration_h=float(x["duration_h"].median()),
            avg_queue=float(x["wait_h"].sum() / span_h),  # Little's law: L = total waiting / window
            utilisation=util, rework_rate=float(x["is_rework"].mean()), sla_violation_rate=sla_rate,
            frequency=float(len(x) / len(cases)), critical_share=float(dominant.get(a, 0) / len(cases))))
    m = pd.DataFrame(rows)

    unavailable = [k for k in DEFAULT_WEIGHTS if m[k].isna().all()]
    usable = [k for k in DEFAULT_WEIGHTS if k not in unavailable]
    total_w = sum(w[k] for k in usable)
    if total_w <= 0:
        raise ValueError("All positively weighted metrics are unavailable for this dataset.")
    norm = pd.DataFrame(index=m.index)
    for k in usable:
        v = m[k].astype(float)
        lo, hi = v.min(), v.max()
        norm[k] = ((v - lo) / (hi - lo)).fillna(0.0) if hi - lo > 1e-12 else 0.0

    items = []
    for i, r in m.iterrows():
        comps = [dict(metric=k, label=LABELS[k], raw=None if pd.isna(r[k]) else float(r[k]),
                      normalised=float(norm.at[i, k]), weight=w[k] / total_w,
                      contribution=float(100 * norm.at[i, k] * w[k] / total_w)) for k in usable]
        comps.sort(key=lambda c: -c["contribution"])
        score = sum(c["contribution"] for c in comps)
        enough = r["events"] >= MIN_EVENTS
        sev = ("insufficient data" if not enough else
               "high" if score >= HIGH else "medium" if score >= MEDIUM else "low")
        ev = [f"Median wait {r.median_wait_h:.1f} h, 95th percentile {r.p95_wait_h:.1f} h across {int(r.events):,} events.",
              f"On average {r.avg_queue:.1f} cases were waiting for this activity at any moment.",
              f"Largest time contributor in {100 * r.critical_share:.0f}% of cases."]
        if pd.notna(r.utilisation):
            ev.append(f"Resources performing it are {100 * r.utilisation:.0f}% utilised (assuming {hours_per_day:g} h/day, 5 days/week).")
        if pd.notna(r.sla_violation_rate):
            ev.append(f"{100 * r.sla_violation_rate:.0f}% of cases passing through breached SLA (association, not proof of cause).")
        rec = {k: (None if pd.isna(v) else v) if not isinstance(v, str) else v for k, v in r.items()}
        rec.update(score=float(score), severity=sev, components=comps, evidence=ev)
        items.append(rec)
    items.sort(key=lambda r: -r["score"])
    return dict(items=items, weights=w, unavailable_metrics=unavailable, thresholds=dict(high=HIGH, medium=MEDIUM),
                resource_load=load,
                caveat="Scores rank activities relative to each other within this process. They show association with "
                       "delay, not proven causation; validate with process owners before acting.")
