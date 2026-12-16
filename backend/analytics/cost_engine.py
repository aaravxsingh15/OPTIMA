"""Cost intelligence: direct expenditure vs. estimated opportunity cost, and investment maths.

processing_cost is treated as the all-in cost of an event. hourly_resource_cost x duration is used only
where processing_cost is missing, so labour is never counted twice. Waiting time is never costed unless
the user supplies a delay cost per hour.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

CURRENCIES = ("INR", "USD", "EUR", "GBP")


def event_cost(d: pd.DataFrame) -> pd.Series:
    cost = pd.Series(np.nan, index=d.index, dtype=float)
    if "processing_cost" in d:
        cost = d["processing_cost"].astype(float)
    if "hourly_resource_cost" in d:
        cost = cost.fillna(d["hourly_resource_cost"].astype(float) * d["duration_h"])
    return cost


def net_annual_benefit(annual_savings: float, recurring_cost: float) -> float:
    return annual_savings - recurring_cost


def first_year_net_benefit(annual_savings: float, recurring_cost: float, one_time_cost: float) -> float:
    return net_annual_benefit(annual_savings, recurring_cost) - one_time_cost


def roi_pct(net_benefit: float, investment: float) -> float | None:
    """None when there is no positive investment: ROI is undefined, not infinite."""
    return None if investment <= 0 else 100.0 * net_benefit / investment


def payback_months(investment: float, annual_net_benefit: float) -> float | None:
    """0 for no investment; None when the benefit never repays the investment."""
    if investment <= 0:
        return 0.0
    return None if annual_net_benefit <= 0 else 12.0 * investment / annual_net_benefit


def convert(amount: float, rate: float | None) -> float:
    if rate is None or not math.isfinite(rate) or rate <= 0:
        raise ValueError("Currency conversion requires a positive user-supplied exchange rate.")
    return amount * rate


def business_case(annual_savings: float, recurring: float, one_time: float) -> dict:
    net, first = net_annual_benefit(annual_savings, recurring), first_year_net_benefit(annual_savings, recurring, one_time)
    invest = one_time + recurring
    return dict(annual_savings=annual_savings, recurring_cost=recurring, one_time_cost=one_time,
                net_annual_benefit=net, first_year_net_benefit=first, first_year_investment=invest,
                roi_first_year_pct=roi_pct(first, invest), payback_months=payback_months(one_time, net))


def analyse(d: pd.DataFrame, cases: pd.DataFrame, load: dict, assumptions: dict | None = None) -> dict:
    a = assumptions or {}
    span_days = max((cases["end_h"].max() - cases["start_h"].min()) / 24.0, 1 / 24)
    annual = 365.0 / span_days
    c = event_cost(d)
    covered = int(c.notna().sum())
    if covered == 0:
        return dict(available=False, reason="No processing_cost or hourly_resource_cost values were supplied, "
                                            "so costs are not calculated.")
    x = d.assign(cost=c)
    total = float(c.sum())
    rework = float(x.loc[x["is_rework"], "cost"].sum())
    per_case = x.groupby("case_id")["cost"].sum(min_count=1).dropna()

    def group(col: str) -> list[dict]:
        if col not in x or not x[col].notna().any():
            return []
        out = []
        for k, g in x.dropna(subset=[col]).groupby(col):
            mean, sd = float(g["cost"].mean()), float(g["cost"].std(ddof=1)) if len(g) > 1 else 0.0
            out.append(dict(name=k, cost=float(g["cost"].sum()), events=int(len(g)), avg_cost=mean,
                            rework_cost=float(g.loc[g["is_rework"], "cost"].sum()),
                            share_pct=100 * float(g["cost"].sum()) / total if total else 0.0,
                            cv=sd / mean if mean > 0 else None))
        return sorted(out, key=lambda r: -r["cost"])

    delay_rate, penalty = a.get("delay_cost_per_hour"), a.get("sla_penalty_per_breach")
    violations = int(cases["sla_violated"].dropna().astype(bool).sum()) if "sla_violated" in cases else None
    delay = dict(
        waiting_hours=float(cases["wait_h"].sum()), sla_breaches=violations,
        delay_opportunity_cost=float(cases["wait_h"].sum() * delay_rate) if delay_rate else None,
        sla_penalty_cost=float(violations * penalty) if penalty and violations is not None else None,
        note="Waiting is not assumed to consume labour. Values appear only when you supply a delay cost or penalty.")

    capacity = dict(available=False)
    if load.get("available") and load.get("departments") and "hourly_resource_cost" in d and d["hourly_resource_cost"].notna().any():
        rates = d.dropna(subset=["hourly_resource_cost"]).groupby("department")["hourly_resource_cost"].mean()
        rows = []
        for r in load["departments"]:
            if r["department"] in rates:
                rate, idle = float(rates[r["department"]]), max(0.0, r["capacity_h"] - r["busy_h"])
                rows.append(dict(**r, hourly_cost=rate, capacity_cost=r["capacity_h"] * rate, idle_h=idle,
                                 unused_capacity_cost=idle * rate))
        capacity = dict(available=True, departments=rows, total_capacity_cost=sum(r["capacity_cost"] for r in rows),
                        unused_capacity_cost=sum(r["unused_capacity_cost"] for r in rows),
                        note="Estimated opportunity value of unused capacity. Staff may do work that is not in this log, "
                             "so this is NOT a cash saving and is not added to direct cost.")
    q = per_case.quantile([0.05, 0.5, 0.95])
    by_activity = group("activity")
    return dict(
        available=True, total_cost=total, cost_per_case=float(per_case.mean()), median_cost_per_case=float(q[0.5]),
        covered_events=covered, coverage_pct=100 * covered / len(d), annualisation_factor=annual,
        annualised_total_cost=total * annual, rework_cost=rework, rework_share_pct=100 * rework / total if total else 0.0,
        variability=dict(std=float(per_case.std(ddof=1)) if len(per_case) > 1 else 0.0,
                         cv=float(per_case.std(ddof=1) / per_case.mean()) if len(per_case) > 1 and per_case.mean() > 0 else None,
                         p5=float(q[0.05]), p95=float(q[0.95])),
        by_department=group("department"), by_activity=by_activity, delay=delay, capacity=capacity,
        waterfall=[dict(name=r["name"], value=r["cost"] - r["rework_cost"]) for r in by_activity] +
                  [dict(name="Rework (all activities)", value=rework)],
        basis="processing_cost where supplied, otherwise hourly_resource_cost x duration")
