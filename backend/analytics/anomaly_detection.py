"""Model A: event-level anomaly detection with Isolation Forest.

Features are robust z-scores of log1p(value) WITHIN each activity, so a long activity is not flagged
merely for being a long activity.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .cost_engine import event_cost

MIN_EVENTS, MIN_PER_ACTIVITY = 200, 10
LABELS = {"duration_h": "Processing duration (h)", "wait_h": "Waiting time (h)", "cost": "Event cost",
          "resource_cost": "Resource consumption (hours x rate)"}


def analyse(d: pd.DataFrame, contamination: float = 0.02, seed: int = 42) -> dict:
    if not 0.001 <= contamination <= 0.2:
        raise ValueError("Contamination must be between 0.001 and 0.2.")
    if len(d) < MIN_EVENTS:
        return dict(available=False, reason=f"At least {MIN_EVENTS} events are needed; this selection has {len(d)}.")
    raw = pd.DataFrame({"duration_h": d["duration_h"], "wait_h": d["wait_h"]})
    c = event_cost(d)
    if c.notna().mean() > 0.8:
        raw["cost"] = c
    if "hourly_resource_cost" in d and d["hourly_resource_cost"].notna().mean() > 0.8:
        raw["resource_cost"] = d["hourly_resource_cost"] * d["duration_h"]
    size = d.groupby("activity")["activity"].transform("size")
    mask = (size >= MIN_PER_ACTIVITY) & raw.notna().all(axis=1)
    raw, act = raw[mask], d.loc[mask, "activity"]
    if len(raw) < MIN_EVENTS:
        return dict(available=False, reason="Too few complete events per activity for a reliable model.")

    z, med = pd.DataFrame(index=raw.index), pd.DataFrame(index=raw.index)
    for k in raw:
        v = np.log1p(raw[k].clip(lower=0))
        centre = v.groupby(act).transform("median")
        mad = (v - centre).abs().groupby(act).transform("median") * 1.4826
        sd = v.groupby(act).transform("std")
        scale = mad.where(mad > 1e-6, sd).where(lambda s: s > 1e-6, 1.0)
        z[k] = ((v - centre) / scale).clip(-12, 12)
        med[k] = raw[k].groupby(act).transform("median")

    model = IsolationForest(n_estimators=150, contamination=contamination, random_state=seed, n_jobs=1).fit(z.to_numpy())
    score = -model.score_samples(z.to_numpy())
    flag = model.predict(z.to_numpy()) == -1
    order = np.argsort(-score)
    items = []
    for i in order[: min(int(flag.sum()), 200)]:
        idx = raw.index[i]
        ex = sorted((dict(feature=k, label=LABELS[k], value=float(raw.at[idx, k]), activity_median=float(med.at[idx, k]),
                          robust_z=float(z.at[idx, k])) for k in raw), key=lambda r: -abs(r["robust_z"]))
        items.append(dict(event_index=int(idx), case_id=d.at[idx, "case_id"], activity=d.at[idx, "activity"],
                          start=d.at[idx, "start_timestamp"].isoformat(), score=float(score[i]), explanation=ex,
                          reason=f"{ex[0]['label']} is {ex[0]['value']:.1f} vs. an activity median of "
                                 f"{ex[0]['activity_median']:.1f} (robust z = {ex[0]['robust_z']:+.1f})."))
    rng = np.random.default_rng(seed)
    normal = np.flatnonzero(~flag)
    pick = np.concatenate([np.flatnonzero(flag)[:250], rng.choice(normal, min(500, len(normal)), replace=False)])
    scatter = [dict(duration_h=float(raw["duration_h"].iat[i]), wait_h=float(raw["wait_h"].iat[i]),
                    score=float(score[i]), anomaly=bool(flag[i]), activity=act.iat[i]) for i in pick]
    by_act = act[flag].value_counts()
    return dict(available=True, events_scored=int(len(raw)), anomalies=int(flag.sum()), contamination=contamination,
                features=[LABELS[k] for k in raw], items=items, scatter=scatter,
                flagged_indices=[int(v) for v in raw.index[flag]],
                by_activity=[dict(activity=k, count=int(v)) for k, v in by_act.items()],
                limitations=["The number of flags is set by the contamination setting; it is not an estimate of how many "
                             "true anomalies exist.", "Scores are relative. A flag means statistically unusual, not wrong."])
