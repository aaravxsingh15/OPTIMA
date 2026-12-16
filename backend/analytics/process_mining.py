"""Process mining: directly-follows graph, variants, waiting/cycle time, rework, throughput, SLA.

Definitions
  waiting before event i = max(0, start_i - latest end of all earlier-starting events in the case)
  active time of a case  = length of the UNION of its event intervals (overlaps counted once)
  cycle time             = last end - first start
  => cycle time = active time + total waiting time, even with parallel work.
"""
from __future__ import annotations

import math

import networkx as nx
import numpy as np
import pandas as pd

HOUR_NS = 3_600_000_000_000


def _epoch_h(s: pd.Series) -> np.ndarray:
    """UTC timestamps as float hours, independent of the pandas datetime resolution."""
    return (s - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().to_numpy(dtype=float) / 3600.0


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Add per-event waiting time, overlap flag, incremental active time, position and rework marker."""
    d = df.sort_values(["case_id", "start_timestamp", "end_timestamp"], kind="mergesort").reset_index(drop=True)
    s, e = _epoch_h(d["start_timestamp"]), _epoch_h(d["end_timestamp"])
    codes = pd.factorize(d["case_id"])[0]
    n = len(d)
    wait, active, prev_end = np.zeros(n), np.zeros(n), np.full(n, np.nan)
    overlap = np.zeros(n, dtype=bool)
    run_end, last = 0.0, -1
    for i in range(n):
        if codes[i] != last:
            last = codes[i]
            active[i] = e[i] - s[i]
            run_end = e[i]
            continue
        prev_end[i] = run_end
        gap = s[i] - run_end
        if gap >= 0:
            wait[i] = gap
            active[i] = e[i] - s[i]
        else:
            overlap[i] = True
            active[i] = max(0.0, e[i] - run_end)
        run_end = max(run_end, e[i])
    d["start_h"], d["end_h"] = s, e
    d["wait_h"], d["active_h"], d["prev_end_h"], d["overlaps_previous"] = wait, active, prev_end, overlap
    d["position"] = d.groupby("case_id").cumcount()
    d["is_repeat"] = d.groupby(["case_id", "activity"]).cumcount() > 0
    if "rework_flag" in d and d["rework_flag"].notna().any():
        d["is_rework"] = d["rework_flag"].map(lambda v: v is True or v is np.True_).astype(bool)
    else:
        d["is_rework"] = d["is_repeat"]
    return d


def case_table(d: pd.DataFrame) -> pd.DataFrame:
    g = d.groupby("case_id", sort=False)
    c = pd.DataFrame({
        "start": g["start_timestamp"].min(), "end": g["end_timestamp"].max(),
        "start_h": g["start_h"].min(), "end_h": g["end_h"].max(),
        "events": g.size(), "wait_h": g["wait_h"].sum(), "active_h": g["active_h"].sum(),
        "rework_events": g["is_rework"].sum(), "repeats": g["is_repeat"].sum(),
    })
    c["cycle_h"] = c["end_h"] - c["start_h"]
    c["variant"] = g["activity"].agg(lambda x: " → ".join(x))
    for col in ("sla_hours", "priority", "customer_segment"):
        if col in d:
            c[col] = g[col].first()
    if "sla_hours" in c:
        has = c["sla_hours"].notna()
        c["sla_violated"] = pd.Series(np.where(has, c["cycle_h"] > c["sla_hours"], None), index=c.index, dtype=object)
    return c


def apply_filters(d: pd.DataFrame, f: dict | None) -> pd.DataFrame:
    """Case-level filtering: a case is kept whole if it matches, so flows are never truncated."""
    f = f or {}
    keep = pd.Series(True, index=pd.Index(d["case_id"].unique()))

    def restrict(ids) -> None:
        nonlocal keep
        keep &= keep.index.isin(ids)

    for key in ("department", "activity", "priority"):
        if f.get(key) and key in d:
            restrict(d.loc[d[key] == f[key], "case_id"].unique())
    if f.get("case_id"):
        restrict(d.loc[d["case_id"].str.upper() == str(f["case_id"]).strip().upper(), "case_id"].unique())
    starts = d.groupby("case_id")["start_timestamp"].min()
    if f.get("date_from"):
        restrict(starts[starts >= pd.Timestamp(f["date_from"], tz="UTC")].index)
    if f.get("date_to"):
        restrict(starts[starts < pd.Timestamp(f["date_to"], tz="UTC") + pd.Timedelta(days=1)].index)
    if f.get("variant"):
        v = d.groupby("case_id")["activity"].agg(lambda x: " → ".join(x))
        restrict(v[v == f["variant"]].index)
    return d[d["case_id"].isin(keep.index[keep])].reset_index(drop=True)


def build_graph(d: pd.DataFrame) -> nx.DiGraph:
    """Directly-follows graph, successors ordered by start time within each case."""
    g = nx.DiGraph()
    for a, x in d.groupby("activity"):
        g.add_node(a, frequency=int(len(x)), cases=int(x["case_id"].nunique()),
                   avg_duration_h=float(x["duration_h"].mean()), median_duration_h=float(x["duration_h"].median()),
                   avg_wait_h=float(x["wait_h"].mean()), median_wait_h=float(x["wait_h"].median()),
                   mean_position=float(x["position"].mean()))
    nxt = d[["case_id", "activity", "wait_h", "overlaps_previous"]].copy()
    nxt["prev"] = nxt.groupby("case_id")["activity"].shift(1)
    nxt = nxt[nxt["prev"].notna()]
    for (a, b), x in nxt.groupby(["prev", "activity"]):
        g.add_edge(a, b, frequency=int(len(x)), avg_wait_h=float(x["wait_h"].mean()),
                   median_wait_h=float(x["wait_h"].median()), p95_wait_h=float(x["wait_h"].quantile(0.95)),
                   overlap_share=float(x["overlaps_previous"].mean()))
    return g


def _hist(values: np.ndarray, bins: int = 24) -> list[dict]:
    if len(values) == 0:
        return []
    hi = float(np.quantile(values, 0.99)) or 1.0
    counts, edges = np.histogram(np.clip(values, 0, hi), bins=bins, range=(0, hi))
    return [dict(x0=float(edges[i]), x1=float(edges[i + 1]), count=int(counts[i])) for i in range(bins)]


def analyse(d: pd.DataFrame, cases: pd.DataFrame) -> dict:
    g = build_graph(d)
    n_cases = len(cases)
    span_days = max((cases["end_h"].max() - cases["start_h"].min()) / 24.0, 1 / 24)

    vc = cases.groupby("variant").agg(cases=("cycle_h", "size"), avg_cycle_h=("cycle_h", "mean"),
                                      median_cycle_h=("cycle_h", "median")).sort_values("cases", ascending=False)
    share = vc["cases"] / n_cases
    entropy = float(-(share * np.log2(share)).sum())

    start_acts = d[d["position"] == 0]["activity"].value_counts().to_dict()
    end_acts = d.groupby("case_id")["activity"].last().value_counts().to_dict()

    # left-to-right layering by mean position
    layers: list[list[str]] = []
    prev_pos = None
    for a in sorted(g.nodes, key=lambda k: g.nodes[k]["mean_position"]):
        pos = g.nodes[a]["mean_position"]
        if prev_pos is not None and pos - prev_pos < 0.45 and len(layers[-1]) < 3:
            layers[-1].append(a)
        else:
            layers.append([a])
        prev_pos = pos
    coord = {a: (li, yi, len(layer)) for li, layer in enumerate(layers) for yi, a in enumerate(layer)}
    nodes = [dict(id=a, layer=coord[a][0], slot=coord[a][1], layer_size=coord[a][2],
                  start_cases=int(start_acts.get(a, 0)), end_cases=int(end_acts.get(a, 0)), **g.nodes[a]) for a in g.nodes]
    edges = [dict(source=a, target=b, **data) for a, b, data in g.edges(data=True)]
    loops = [dict(activity=a, cases_with_repeat=int(x["case_id"].nunique()), repeat_events=int(len(x)),
                  repeat_hours=float(x["duration_h"].sum()))
             for a, x in d[d["is_repeat"]].groupby("activity")]
    loops.sort(key=lambda r: -r["repeat_events"])
    cyclic = [sorted(c) for c in nx.strongly_connected_components(g) if len(c) > 1]

    sla = dict(available=False)
    if "sla_violated" in cases and cases["sla_violated"].notna().any():
        v = cases["sla_violated"].dropna().astype(bool)
        sla = dict(available=True, cases_with_sla=int(len(v)), violations=int(v.sum()),
                   compliance_pct=float(100 * (1 - v.mean())))

    months = cases["end"].dt.strftime("%Y-%m")
    trend = cases.assign(m=months).groupby("m").agg(completed=("cycle_h", "size"), median_cycle_h=("cycle_h", "median"))
    arrivals = cases["start"].dt.strftime("%Y-%m").value_counts()

    dow = d[d["position"] > 0].assign(dow=d["start_timestamp"].dt.day_of_week)
    hm = dow.groupby(["activity", "dow"])["wait_h"].median()
    heat = [dict(activity=a, day=int(k), median_wait_h=float(v)) for (a, k), v in hm.items()]

    depts = []
    if "department" in d and d["department"].notna().any():
        for name, x in d.dropna(subset=["department"]).groupby("department"):
            w, p = float(x["wait_h"].sum()), float(x["duration_h"].sum())
            depts.append(dict(department=name, events=int(len(x)), processing_h=p, waiting_h=w,
                              median_wait_h=float(x["wait_h"].median()),
                              flow_efficiency_pct=100 * p / (p + w) if p + w > 0 else None))
        depts.sort(key=lambda r: r["flow_efficiency_pct"] or 0)

    n, m = g.number_of_nodes(), g.number_of_edges()
    return dict(
        summary=dict(
            cases=n_cases, events=int(len(d)), activities=n, span_days=span_days,
            avg_cycle_h=float(cases["cycle_h"].mean()), median_cycle_h=float(cases["cycle_h"].median()),
            p95_cycle_h=float(cases["cycle_h"].quantile(0.95)),
            avg_active_h=float(cases["active_h"].mean()), avg_wait_h=float(cases["wait_h"].mean()),
            avg_processing_h=float(d["duration_h"].mean()), median_processing_h=float(d["duration_h"].median()),
            flow_efficiency_pct=float(100 * cases["active_h"].sum() / cases["cycle_h"].sum())
            if cases["cycle_h"].sum() > 0 else None,
            throughput_per_day=n_cases / span_days,
            rework_case_rate_pct=float(100 * (cases["rework_events"] > 0).mean()),
            rework_event_rate_pct=float(100 * d["is_rework"].mean()),
            overlapping_events=int(d["overlaps_previous"].sum()), sla=sla),
        complexity=dict(variants=int(len(vc)), edges=m, graph_density=float(nx.density(g)) if n > 1 else 0.0,
                        cyclomatic_number=int(m - n + 2 * nx.number_weakly_connected_components(g)),
                        variant_entropy_bits=entropy,
                        normalised_entropy=entropy / math.log2(len(vc)) if len(vc) > 1 else 0.0,
                        top5_variant_coverage_pct=float(100 * share.head(5).sum())),
        nodes=nodes, edges=edges, rework_loops=loops, cyclic_groups=cyclic,
        variants=[dict(variant=k, cases=int(r.cases), share_pct=float(100 * r.cases / n_cases),
                       avg_cycle_h=float(r.avg_cycle_h), median_cycle_h=float(r.median_cycle_h))
                  for k, r in vc.head(25).iterrows()],
        cycle_histogram=_hist(cases["cycle_h"].to_numpy()), waiting_heatmap=heat, departments=depts,
        monthly=[dict(month=k, completed=int(r.completed), started=int(arrivals.get(k, 0)),
                      median_cycle_h=float(r.median_cycle_h)) for k, r in trend.iterrows()],
    )
