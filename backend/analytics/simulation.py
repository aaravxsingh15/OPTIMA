"""What-if scenarios and Monte Carlo simulation. All outputs are SIMULATED, not forecasts or guarantees.

Annual cost model (C = baseline annual direct cost, s = rework share, L = labour share):
  do-nothing  = C * V * [L*(1+r) + (1-L)]
  scenario    = C * V * [L*(1+r)*(1+t)*(1-f) + (1-L)] * [(1-s) + s*(1+w)]  +  extra headcount cost
  V volume factor, r rate change, t duration change, f automated share of labour, w rework change.
Volume and rate changes hit both sides, so growth is never mistaken for a loss or a saving.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import spearmanr

from .cost_engine import business_case

LEVERS = ["automation_pct", "duration_change_pct", "rework_change_pct"]
DEFAULT_UNCERTAINTY = {
    "automation_pct": dict(dist="triangular", low=0.5, mode=1.0, high=1.25),
    "duration_change_pct": dict(dist="triangular", low=0.5, mode=1.0, high=1.25),
    "rework_change_pct": dict(dist="triangular", low=0.5, mode=1.0, high=1.25),
    "volume": dict(dist="normal", low=0.9, mode=1.0, high=1.1),
    "one_time_cost": dict(dist="triangular", low=0.9, mode=1.0, high=1.5),
    "recurring_cost": dict(dist="triangular", low=0.9, mode=1.0, high=1.3),
}
NAMES = {"automation_pct": "Automation effect", "duration_change_pct": "Duration effect", "rework_change_pct": "Rework effect",
         "volume": "Process volume", "one_time_cost": "One-time cost", "recurring_cost": "Recurring cost"}
MAX_SIMS = 50_000


def _validate(base: dict, lev: dict) -> None:
    if not base.get("annual_cost") or base["annual_cost"] <= 0:
        raise ValueError("A positive baseline annual cost is required.")
    if not 0 <= base.get("rework_share", 0) <= 1 or not 0 <= base.get("labour_share", 1) <= 1:
        raise ValueError("Rework share and labour share must be between 0 and 1.")
    if not 0 <= lev.get("automation_pct", 0) <= 100:
        raise ValueError("Automation must be between 0 and 100%.")
    for k in ("duration_change_pct", "rework_change_pct", "volume_change_pct", "demand_change_pct", "resource_cost_change_pct"):
        if lev.get(k, 0) < -100:
            raise ValueError(f"{k} cannot be below -100%.")
    if lev.get("one_time_cost", 0) < 0 or lev.get("recurring_cost", 0) < 0:
        raise ValueError("Implementation costs cannot be negative.")


def evaluate(base: dict, lev: dict, mult: dict | None = None) -> dict:
    """Vectorised model; `mult` scales levers and costs and may hold scalars or arrays."""
    k = {n: 1.0 for n in DEFAULT_UNCERTAINTY} | (mult or {})
    C, s, L = base["annual_cost"], base.get("rework_share", 0.0), base.get("labour_share", 1.0)
    V = (1 + lev.get("volume_change_pct", 0) / 100) * (1 + lev.get("demand_change_pct", 0) / 100) * k["volume"]
    r = 1 + lev.get("resource_cost_change_pct", 0) / 100
    f = np.clip(lev.get("automation_pct", 0) / 100 * k["automation_pct"], 0, 1)
    t = np.maximum(1 + lev.get("duration_change_pct", 0) / 100 * k["duration_change_pct"], 0)
    w = np.maximum(1 + lev.get("rework_change_pct", 0) / 100 * k["rework_change_pct"], 0)
    rework = (1 - s) + s * w
    nothing = C * V * (L * r + (1 - L))
    process = C * V * (L * r * t * (1 - f) + (1 - L)) * rework
    staff = lev.get("employee_change", 0) * base.get("fte_annual_cost", 0.0) * r
    realise = lev.get("realisation_pct", 100) / 100
    savings = (nothing - process) * realise - staff + lev.get("reallocation_saving", 0)
    one, rec = lev.get("one_time_cost", 0) * k["one_time_cost"], lev.get("recurring_cost", 0) * k["recurring_cost"]
    out = dict(do_nothing_cost=nothing, scenario_cost=process + staff, savings=savings, one_time=one, recurring=rec,
               annual_net=savings - rec, first_year_net=savings - rec - one)
    if base.get("annual_hours") and base.get("capacity_hours") and base.get("headcount"):
        cap = base["capacity_hours"] * (base["headcount"] + lev.get("employee_change", 0)) / base["headcount"]
        out["utilisation"] = base["annual_hours"] * V * t * (1 - f) * rework / cap if cap > 0 else None
    return out


def draw(rng: np.random.Generator, spec: dict, n: int) -> np.ndarray:
    lo, mo, hi, dist = float(spec["low"]), float(spec["mode"]), float(spec["high"]), spec.get("dist", "triangular")
    if not lo <= mo <= hi or lo < 0:
        raise ValueError("Uncertainty ranges need 0 <= low <= mode <= high.")
    if hi - lo < 1e-12 or dist == "fixed":
        return np.full(n, mo)
    if dist == "triangular":
        return rng.triangular(lo, mo, hi, n)
    if dist == "uniform":
        return rng.uniform(lo, hi, n)
    if dist == "normal":  # low/high read as the 5th/95th percentiles
        return np.maximum(rng.normal(mo, (hi - lo) / 3.29, n), 0)
    if dist == "lognormal":
        if lo <= 0:
            raise ValueError("A lognormal range needs low > 0.")
        return rng.lognormal(np.log(mo), np.log(hi / lo) / 3.29, n)
    raise ValueError(f"Unknown distribution '{dist}'.")


def simulate(base: dict, levers: dict, uncertainty: dict | None = None, n: int = 5000, seed: int = 42) -> dict:
    _validate(base, levers)
    if not 100 <= n <= MAX_SIMS:
        raise ValueError(f"Simulations must be between 100 and {MAX_SIMS}.")
    unc = {k: {**v, **((uncertainty or {}).get(k) or {})} for k, v in DEFAULT_UNCERTAINTY.items()}

    def scenario(name: str, mult: dict, note: str) -> dict:
        r = evaluate(base, levers, mult)
        return dict(name=name, note=note, **{k: None if v is None else float(v) for k, v in r.items()},
                    business_case=business_case(float(r["savings"]), float(r["recurring"]), float(r["one_time"])))

    good = {k: unc[k]["high"] for k in LEVERS} | {k: unc[k]["low"] for k in ("one_time_cost", "recurring_cost")}
    bad = {k: unc[k]["low"] for k in LEVERS} | {k: unc[k]["high"] for k in ("one_time_cost", "recurring_cost")}
    idle = evaluate(base, {k: levers.get(k, 0) for k in ("volume_change_pct", "demand_change_pct", "resource_cost_change_pct")})
    baseline = dict(name="Baseline", note="No intervention; volume and rate changes still apply.",
                    **{k: None if v is None else float(v) for k, v in idle.items()}, business_case=business_case(0, 0, 0))
    scenarios = [baseline, scenario("Conservative", bad, "Levers at their low range, implementation costs at their high range."),
                 scenario("Expected", {}, "Your inputs as entered."),
                 scenario("Optimistic", good, "Levers at their high range, implementation costs at their low range.")]

    rng = np.random.default_rng(seed)
    draws = {k: draw(rng, unc[k], n) for k in unc}
    net = np.broadcast_to(np.asarray(evaluate(base, levers, draws)["first_year_net"], float), (n,))
    counts, edges = np.histogram(net, bins=30)
    tornado = []
    for k in unc:
        a, b = (float(evaluate(base, levers, {k: unc[k][q]})["first_year_net"]) for q in ("low", "high"))
        rho = float(spearmanr(draws[k], net).statistic) if np.ptp(draws[k]) > 0 and np.ptp(net) > 0 else 0.0
        tornado.append(dict(parameter=k, label=NAMES[k], at_low=a, at_high=b, swing=abs(b - a), rank_correlation=rho))
    tornado.sort(key=lambda r: -r["swing"])
    return dict(
        simulated=True, scenarios=scenarios, uncertainty=unc, sensitivity=tornado,
        monte_carlo=dict(n=n, seed=seed, metric="First-year net benefit", mean=float(net.mean()), median=float(np.median(net)),
                         p5=float(np.quantile(net, 0.05)), p95=float(np.quantile(net, 0.95)), prob_positive=float((net > 0).mean()),
                         histogram=[dict(x0=float(edges[i]), x1=float(edges[i + 1]), count=int(counts[i])) for i in range(len(counts))]),
        disclaimer="Simulated from your assumptions. Not a forecast or a guarantee of savings.")
