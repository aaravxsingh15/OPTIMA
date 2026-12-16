"""Runs the full analysis for one prepared event log and assembles the JSON response."""
from __future__ import annotations

import math
import time

import numpy as np
import pandas as pd

from . import anomaly_detection, bottlenecks, cost_engine, optimization, prediction, process_mining, recommendations
from .ingestion import IngestionError, Prepared

KPI_DEFINITIONS = {
    "total_cost": "Sum of event cost over the analysed period (processing_cost, or hourly cost x duration where it is missing).",
    "avg_cycle_h": "Mean of last event end minus first event start, per case, in elapsed (calendar) hours.",
    "throughput_per_day": "Cases divided by calendar days between the first start and the last end.",
    "sla_compliance_pct": "Share of cases whose cycle time is within sla_hours. Cases without an SLA are left out.",
    "rework_case_rate_pct": "Share of cases with at least one rework event.",
    "bottlenecks": "Activities with a bottleneck score in the medium or high band.",
    "capacity_recovery_h": "Annualised rework hours x rework reduction assumption. Hours, not cash.",
    "realizable_savings": "Sum of recommendation savings after the realisation factor, before implementation cost.",
}


def clean(o):
    """Make results strictly JSON-safe (no NaN/inf, no numpy scalars)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


def run(p: Prepared, config: dict | None = None, source: dict | None = None, with_frame: bool = False):
    cfg = config or {}
    t0, timing = time.perf_counter(), {}

    def lap(name: str) -> None:
        nonlocal t0
        timing[name] = round(time.perf_counter() - t0, 3)
        t0 = time.perf_counter()

    hours = float(cfg.get("hours_per_day") or 8)
    if not 0 < hours <= 24:
        raise ValueError("Working hours per day must be between 0 and 24.")
    d_all = process_mining.enrich(p.df)
    options = dict(
        departments=sorted(d_all["department"].dropna().unique().tolist()) if "department" in d_all else [],
        activities=sorted(d_all["activity"].unique().tolist()),
        priorities=sorted(d_all["priority"].dropna().unique().tolist()) if "priority" in d_all else [])
    d = process_mining.apply_filters(d_all, cfg.get("filters"))
    if d.empty:
        raise IngestionError("No cases match the current filters.")
    cases = process_mining.case_table(d)
    mining = process_mining.analyse(d, cases)
    lap("process_mining")
    bn = bottlenecks.analyse(d, cases, cfg.get("weights"), hours)
    lap("bottlenecks")
    cost = cost_engine.analyse(d, cases, bn["resource_load"], cfg.get("cost_assumptions"))
    lap("cost")
    anomalies = anomaly_detection.analyse(d, float(cfg.get("contamination") or 0.02))
    lap("anomalies")
    pred = prediction.analyse(d)
    lap("prediction")
    recs = recommendations.generate(mining, bn, cost, pred, cfg.get("assumptions"), cfg.get("implementation_costs"))
    lap("recommendations")

    s = mining["summary"]
    annual = 365.0 / s["span_days"]
    opt = optimization.build_inputs(d, bn["resource_load"], s["span_days"])
    rework_h = float(d.loc[d["is_rework"], "duration_h"].sum()) * annual
    kpis = dict(
        total_cost=cost.get("total_cost"), avg_cycle_h=s["avg_cycle_h"], throughput_per_day=s["throughput_per_day"],
        sla_compliance_pct=s["sla"].get("compliance_pct"), rework_case_rate_pct=s["rework_case_rate_pct"],
        bottlenecks=sum(b["severity"] in ("high", "medium") for b in bn["items"]),
        capacity_recovery_h=rework_h * recs["assumptions"]["rework_reduction_pct"] / 100,
        realizable_savings=recs["total_annual_savings"])

    sim = dict(available=False)
    if cost.get("available"):
        labour, fte_cost, heads, cap = 1.0, 0.0, None, None
        if "hourly_resource_cost" in d and d["hourly_resource_cost"].notna().any():
            lab = float((d["hourly_resource_cost"] * d["duration_h"]).sum())
            labour = min(1.0, lab / cost["total_cost"]) if cost["total_cost"] > 0 else 1.0
            fte_cost = float(d["hourly_resource_cost"].mean()) * hours * 5 / 7 * 365
        load = bn["resource_load"]
        if load.get("available"):
            heads = len(load["utilisation"])
            cap = heads * load["available_hours_per_resource"] * annual
        sim = dict(available=True, annual_cost=cost["annualised_total_cost"], rework_share=cost["rework_share_pct"] / 100,
                   labour_share=labour, fte_annual_cost=fte_cost, headcount=heads, capacity_hours=cap,
                   annual_hours=float(d["duration_h"].sum()) * annual, annual_volume=s["cases"] * annual)
    result = clean(dict(
        source=source or {}, quality=p.quality, mapping=p.mapping, filter_options=options, filters=cfg.get("filters") or {},
        kpis=kpis, kpi_definitions=KPI_DEFINITIONS, process=mining, bottlenecks=bn, cost=cost, anomalies=anomalies,
        prediction=pred, optimisation_inputs=opt, simulation_baseline=sim, recommendations=recs,
        currency=cfg.get("currency") or "USD", hours_per_day=hours, timing_s=timing))
    return (result, d) if with_frame else result
