"""Staffing and work allocation as a mixed-integer linear programme (scipy.optimize.milp / HiGHS).

Sets        d in departments, a in activities, E = eligible (d, a) pairs with efficiency e[d,a]
Variables   x[d,a] >= 0  hours of department d on activity a   (continuous)
            n[d]         headcount                             (integer)
            o[d] >= 0    overtime hours                        (continuous)
Minimise    sum_d c[d] * H * n[d]  +  sum_d m * c[d] * o[d]
Subject to  sum_d e[d,a] * x[d,a]  >= D[a] * g                 demand / throughput
            sum_a x[d,a]           <= u * H * n[d] + o[d]      SLA capacity headroom (target utilisation u)
            o[d]                   <= p * H * n[d]             overtime limit
            min_d <= n[d] <= max_d                             staffing limits
            total cost             <= B                        budget (optional)
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

STATUS = {0: "optimal", 1: "limit_reached", 2: "infeasible", 3: "unbounded", 4: "solver_error"}
MAX_PAIRS = 2000


def solve_milp(c, constraints, integrality, bounds, time_limit: float = 10.0) -> dict:
    """Run HiGHS. `x` is only returned if a solution exists; `proven_optimal` only for status 0."""
    r = milp(c=np.asarray(c, float), constraints=constraints, integrality=integrality, bounds=bounds,
             options=dict(time_limit=time_limit, mip_rel_gap=1e-6))
    return dict(status=STATUS.get(r.status, "solver_error"), proven_optimal=bool(r.status == 0), message=str(r.message),
                x=None if r.x is None or r.status not in (0, 1) else np.asarray(r.x), objective=None if r.fun is None else float(r.fun))


def build_inputs(d, load: dict, span_days: float) -> dict:
    """Derive the model's data from the event log. Reports what is missing rather than assuming it."""
    missing = []
    if "department" not in d or not d["department"].notna().any():
        missing.append("department")
    if not load.get("available"):
        missing.append("employee_id or resource_id")
    if "hourly_resource_cost" not in d or not d["hourly_resource_cost"].notna().any():
        missing.append("hourly_resource_cost")
    if missing:
        return dict(available=False, reason="Optimisation needs: " + ", ".join(missing) + ".")
    x = d.dropna(subset=["department"])
    rates = x.groupby("department")["hourly_resource_cost"].mean()
    hours = x.groupby(["department", "activity"])["duration_h"].sum()
    depts = [dict(name=r["department"], headcount=r["headcount"], hourly_cost=float(rates[r["department"]]), min_staff=1,
                  max_staff=max(r["headcount"] * 3, r["headcount"] + 3))
             for r in load["departments"] if r["department"] in rates and np.isfinite(rates[r["department"]])]
    names = {r["name"] for r in depts}
    pairs = [(dp, a, float(h)) for (dp, a), h in hours.items() if dp in names]
    demand: dict[str, float] = {}
    for _, a, h in pairs:
        demand[a] = demand.get(a, 0) + h
    return dict(available=True, span_days=span_days, hours_per_fte=load["available_hours_per_resource"], departments=depts,
                activities=[dict(name=a, demand_h=h) for a, h in demand.items()],
                eligibility=[dict(department=dp, activity=a, efficiency=1.0, current_h=h) for dp, a, h in pairs])


def optimise(inp: dict) -> dict:
    D, A, E = inp["departments"], inp["activities"], inp["eligibility"]
    H, u = float(inp["hours_per_fte"]), float(inp.get("target_utilisation", 0.85))
    g, m, p = float(inp.get("demand_multiplier", 1.0)), float(inp.get("overtime_multiplier", 1.5)), float(inp.get("max_overtime_pct", 0.1))
    budget, span = inp.get("budget"), float(inp.get("span_days", 365))
    if not D or not A or not E or len(E) > MAX_PAIRS:
        raise ValueError("Provide between 1 and 2000 eligible pairs and at least one department and activity.")
    if H <= 0 or span <= 0 or not 0 < u <= 1 or g < 0 or m < 1 or not 0 <= p <= 1:
        raise ValueError("Check parameters: hours > 0, 0 < utilisation <= 1, demand >= 0, overtime premium >= 1, overtime share 0-1.")
    di, ai = {r["name"]: i for i, r in enumerate(D)}, {r["name"]: i for i, r in enumerate(A)}
    for e in E:
        if e["department"] not in di or e["activity"] not in ai or not 0 < float(e.get("efficiency", 1)) <= 2:
            raise ValueError("Eligibility refers to an unknown department or activity, or has efficiency outside (0, 2].")
    ne, nd, na = len(E), len(D), len(A)
    nv = ne + 2 * nd  # [x..., n..., o...]
    rate = np.array([float(r["hourly_cost"]) for r in D])
    lo_n, hi_n = np.array([float(r.get("min_staff", 0)) for r in D]), np.array([float(r.get("max_staff", 1000)) for r in D])
    if (rate < 0).any() or (lo_n < 0).any():
        raise ValueError("Hourly costs and minimum staffing cannot be negative.")
    current_cost = float(sum(r * H * d["headcount"] for r, d in zip(rate, D)))
    demand = np.array([float(a["demand_h"]) * g for a in A])
    result = dict(
        formulation=dict(
            objective="Minimise  Σ_d c_d·H·n_d + Σ_d m·c_d·o_d",
            variables=[f"x[d,a]: hours by department and activity ({ne} continuous)", f"n[d]: headcount ({nd} integer)",
                       f"o[d]: overtime hours ({nd} continuous)"],
            constraints=[f"Demand and throughput: Σ_d e·x[d,a] ≥ {g:g} × observed hours, for each of {na} activities",
                         f"SLA capacity: Σ_a x[d,a] ≤ {u:.0%}·H·n[d] + o[d], with H = {H:,.0f} h per person",
                         f"Overtime: o[d] ≤ {p:.0%}·H·n[d], paid at {m:g}× rate", "Staffing: min_d ≤ n[d] ≤ max_d, n[d] integer",
                         "Eligibility: x[d,a] exists only for permitted pairs"] +
                        ([f"Budget: total cost ≤ {float(budget):,.0f}"] if budget else [])),
        current_cost=current_cost, span_days=span)
    if (lo_n > hi_n).any():
        return dict(**result, status="infeasible", proven_optimal=False, solution=None,
                    message="A department has minimum staffing above its maximum.")

    c = np.concatenate([np.zeros(ne), rate * H, m * rate])
    rows, lo, hi = [], [], []
    for k in range(na):
        r = np.zeros(nv)
        for j, e in enumerate(E):
            if ai[e["activity"]] == k:
                r[j] = float(e.get("efficiency", 1))
        rows.append(r), lo.append(demand[k]), hi.append(np.inf)
    for k in range(nd):
        r = np.zeros(nv)
        for j, e in enumerate(E):
            if di[e["department"]] == k:
                r[j] = 1
        r[ne + k], r[ne + nd + k] = -u * H, -1
        rows.append(r), lo.append(-np.inf), hi.append(0)
        r = np.zeros(nv)
        r[ne + k], r[ne + nd + k] = -p * H, 1
        rows.append(r), lo.append(-np.inf), hi.append(0)
    if budget:
        rows.append(c.copy()), lo.append(-np.inf), hi.append(float(budget))
    s = solve_milp(c, LinearConstraint(np.array(rows), lo, hi), np.r_[np.zeros(ne), np.ones(nd), np.zeros(nd)],
                   Bounds(np.r_[np.zeros(ne), lo_n, np.zeros(nd)], np.r_[np.full(ne, np.inf), hi_n, np.full(nd, np.inf)]))
    result.update(status=s["status"], proven_optimal=s["proven_optimal"], message=s["message"], solution=None)
    if s["x"] is None:
        if s["status"] == "infeasible":
            result["message"] = ("No allocation satisfies every constraint. Raise the budget, maximum staffing, overtime or "
                                 "target utilisation, or lower demand.")
        return result
    x, n, o = s["x"][:ne], np.round(s["x"][ne:ne + nd]), s["x"][ne + nd:]
    cost = float((rate * H * n).sum() + (m * rate * o).sum())
    now = np.zeros(nd)
    for e in E:
        now[di[e["department"]]] += float(e.get("current_h", 0)) * g
    used = np.array([sum(x[j] for j, e in enumerate(E) if di[e["department"]] == k) for k in range(nd)])
    result["solution"] = dict(
        cost=cost, saving=current_cost - cost, annualised_saving=(current_cost - cost) * 365 / span,
        departments=[dict(name=r["name"], current_headcount=int(r["headcount"]), optimised_headcount=int(n[k]),
                          change=int(n[k] - r["headcount"]), current_h=float(now[k]), assigned_h=float(used[k]),
                          overtime_h=float(o[k]), hourly_cost=float(rate[k]),
                          current_utilisation=float(now[k] / (H * r["headcount"])) if r["headcount"] else None,
                          optimised_utilisation=float(used[k] / (H * n[k])) if n[k] else None) for k, r in enumerate(D)],
        allocation=[dict(department=e["department"], activity=e["activity"], current_h=float(e.get("current_h", 0)),
                         optimised_h=float(x[j])) for j, e in enumerate(E)])
    result["current_meets_target"] = bool(all(now[k] <= (u + p) * H * r["headcount"] + 1e-6 for k, r in enumerate(D)))
    result["caveat"] = ("The financial impact is a change in paid capacity cost. It becomes cash only if staffing really changes or "
                        "people are redeployed to valuable work. Work outside this event log is not modelled.")
    return result
