"""Rule-based recommendations. Every rule states its trigger, evidence and arithmetic.

Savings = annualised addressable direct cost x reduction assumption x realisation factor.
Implementation costs are never invented: without user input they, and the net benefit, stay empty.
"""
from __future__ import annotations

import re

from .cost_engine import business_case

DEFAULT_ASSUMPTIONS = {  # illustrative planning assumptions, all user-editable
    "realisation_pct": 50.0, "redesign_reduction_pct": 10.0, "automation_reduction_pct": 40.0,
    "rework_reduction_pct": 30.0, "standardisation_reduction_pct": 5.0, "cost_reduction_pct": 8.0,
    "sla_target_pct": 90.0, "rework_threshold_pct": 10.0, "variant_coverage_threshold_pct": 70.0,
}
APPROVAL = re.compile(r"approv|review|authori[sz]|sign.?off", re.I)


def merged(a: dict | None) -> dict:
    out = {**DEFAULT_ASSUMPTIONS}
    for k, v in (a or {}).items():
        if k in out and v is not None:
            if not 0 <= float(v) <= 100:
                raise ValueError(f"{k} must be between 0 and 100.")
            out[k] = float(v)
    return out


def generate(mining: dict, bn: dict, cost: dict, pred: dict, assumptions: dict | None = None, impl: dict | None = None) -> dict:
    A, impl = merged(assumptions), impl or {}
    s = mining["summary"]
    ok = cost.get("available", False)
    ann = cost.get("annualisation_factor", 0)
    by_act = {r["name"]: r for r in cost.get("by_activity", [])}
    claimed: dict[str, float] = {}  # avoids counting the same spend in two recommendations
    recs: list[dict] = []

    def saving(activity: str, pct: float) -> float | None:
        if not ok or activity not in by_act:
            return None
        base = (by_act[activity]["cost"] - by_act[activity]["rework_cost"]) * ann * (1 - claimed.get(activity, 0))
        claimed[activity] = claimed.get(activity, 0) + (1 - claimed.get(activity, 0)) * pct / 100
        return base * pct / 100 * A["realisation_pct"] / 100

    def add(category, title, problem, data, action, impact, value, how, urgency, risks, metrics) -> None:
        rid = re.sub(r"[^a-z0-9]+", "-", f"{category}-{title}".lower()).strip("-")
        given = impl.get(rid) or {}
        one, rec = given.get("one_time"), given.get("recurring")
        bc = None
        if value is not None and one is not None:
            if float(one) < 0 or float(rec or 0) < 0:
                raise ValueError("Implementation costs cannot be negative.")
            bc = business_case(value, float(rec or 0), float(one))
        recs.append(dict(id=rid, category=category, title=title, problem=problem, supporting_data=data, intervention=action,
                         estimated_impact=impact, annual_savings=value, assumptions=how, implementation_cost=dict(
                             one_time=one, recurring=rec, supplied=one is not None), business_case=bc,
                         priority=urgency, risks=risks, success_metrics=metrics))

    realise = f"{A['realisation_pct']:g}% of the theoretical saving is assumed to be realisable."
    hot = [b for b in bn["items"] if b["severity"] in ("high", "medium") and b["rework_rate"] < 0.9][:3]  # pure rework steps belong to the rework rule
    for b in hot:
        a, pr = b["activity"], "High" if b["severity"] == "high" else "Medium"
        approval = bool(APPROVAL.search(a))
        pct = A["automation_reduction_pct"] if approval else A["redesign_reduction_pct"]
        util = b.get("utilisation")
        wait = f"About {b['total_wait_h'] * 365 / s['span_days']:,.0f} waiting hours a year occur before this step; removing part of them shortens cycle time."
        if approval:
            add("Approval automation", f"Automate low-risk cases in {a}",
                f"{a} is a {b['severity']}-severity bottleneck (score {b['score']:.0f}/100) and its name indicates an approval or review step.",
                b["evidence"], "Define low-risk criteria (value, segment, history) for straight-through approval; keep people on exceptions.",
                wait, saving(a, pct), [f"{pct:g}% of the step's first-time effort can be automated.", realise,
                                       "Approval steps are recognised from the activity name; confirm this is correct."], pr,
                ["Control and audit requirements may limit automation.", "Poor criteria could let bad cases through."],
                [f"Median wait before {a}", "Share of straight-through cases", "Error rate on auto-approved cases"])
        else:
            add("Workflow redesign", f"Redesign the hand-off into {a}",
                f"{a} is a {b['severity']}-severity bottleneck (score {b['score']:.0f}/100).", b["evidence"],
                "Map the hand-off, remove batching, set a pull limit and route ready cases directly to available staff.",
                wait, saving(a, pct), [f"Redesign removes {pct:g}% of the step's first-time effort.", realise], pr,
                ["Waiting may come from outside parties or calendar effects that redesign cannot remove."],
                [f"Median and 95th percentile wait before {a}", "Cases waiting at this step"])
        if util is not None and util > 0.8:
            add("Capacity planning", f"Add headroom at {a}", f"People performing {a} are {100 * util:.0f}% utilised, so queues grow quickly with any demand peak.",
                b["evidence"], "Test an extra person or cross-training in Resource Optimisation before committing.",
                "Lower queueing delay, at the price of extra capacity cost.", None,
                ["Availability is assumed at the configured hours per day, 5 days a week."], pr,
                ["Recorded time may include pauses, which overstates utilisation."], ["Utilisation below 85%", "Queue length"])

    if s["rework_case_rate_pct"] > A["rework_threshold_pct"]:
        top = mining["rework_loops"][0]["activity"] if mining["rework_loops"] else "n/a"
        value = cost["rework_cost"] * ann * A["rework_reduction_pct"] / 100 * A["realisation_pct"] / 100 if ok else None
        add("Rework reduction", "Cut repeat work at source", f"{s['rework_case_rate_pct']:.1f}% of cases contain rework.",
            [f"{s['rework_event_rate_pct']:.1f}% of all events are rework.", f"Most repeated activity: {top}."] +
            ([f"Rework consumed {cost['rework_share_pct']:.1f}% of direct cost."] if ok else []),
            f"Run a root-cause review of the loops around {top}; add entry checks and mandatory fields upstream.",
            f"{A['rework_reduction_pct']:g}% less rework.", value, [f"Rework falls by {A['rework_reduction_pct']:g}%.", realise],
            "High" if s["rework_case_rate_pct"] > 20 else "Medium", ["Some rework is legitimate quality control."],
            ["Share of cases with rework", "First-time-right rate"])

    cov = mining["complexity"]["top5_variant_coverage_pct"]
    if cov < A["variant_coverage_threshold_pct"]:
        pct = A["standardisation_reduction_pct"]
        left = sum((r["cost"] - r["rework_cost"]) * (1 - claimed.get(r["name"], 0)) for r in by_act.values()) if ok else 0
        value = left * ann * (1 - cov / 100) * pct / 100 * A["realisation_pct"] / 100 if ok else None
        add("Process standardisation", "Reduce process variants", f"The five most common paths cover only {cov:.0f}% of cases.",
            [f"{mining['complexity']['variants']} distinct variants were found across {s['cases']:,} cases."],
            "Publish a standard path, define allowed exceptions and monitor conformance.", "More predictable cycle time and training effort.", value,
            [f"Cases outside the top five paths become {pct:g}% cheaper.", realise], "Medium",
            ["Parallel activities finishing in a different order also create variants."], ["Top-five variant coverage", "Number of variants"])

    sla = s["sla"]
    if sla["available"] and sla["compliance_pct"] < A["sla_target_pct"]:
        data = [f"{sla['violations']:,} of {sla['cases_with_sla']:,} cases breached SLA."]
        c = pred.get("classification", {}) if pred.get("available") else {}
        if c.get("available"):
            data.append(f"The breach model reaches recall {c['metrics']['recall']:.2f} and precision {c['metrics']['precision']:.2f} on later, unseen cases.")
        useful = c.get("available") and c.get("confidence") != "low"
        add("SLA improvement", "Intervene early on at-risk cases", f"SLA compliance is {sla['compliance_pct']:.1f}% against a target of {A['sla_target_pct']:g}%.",
            data, "Rank open cases by predicted breach risk and expedite the top of the list daily." if useful else
            "Add ageing alerts at 50% and 75% of the SLA budget. The breach model is not reliable enough to drive this yet.",
            f"Reaching target would avoid about {max(0, (A['sla_target_pct'] - sla['compliance_pct']) / 100 * sla['cases_with_sla'] * 365 / s['span_days']):,.0f} breaches a year.",
            None, ["No saving is claimed unless you supply a penalty per breach."],
            "High" if sla["compliance_pct"] < A["sla_target_pct"] - 10 else "Medium",
            ["Expediting some cases delays others when capacity is fixed."], ["SLA compliance", "Breach recall"])

    dl = sorted(bn["resource_load"].get("departments", []), key=lambda r: r["utilisation"])
    if len(dl) > 1 and dl[-1]["utilisation"] > 0.7 and dl[0]["utilisation"] < 0.4:
        lo, hi = dl[0], dl[-1]
        add("Resource reallocation", f"Balance load between {lo['department']} and {hi['department']}", "Workload is uneven between departments.",
            [f"{hi['department']}: {100 * hi['utilisation']:.0f}% utilised.", f"{lo['department']}: {100 * lo['utilisation']:.0f}% utilised."],
            f"Cross-train {lo['department']} for simple {hi['department']} tasks; test the mix in Resource Optimisation.",
            "Shorter queues without extra headcount.", None, ["The spare time is really available and not used for work outside this log."], "Medium",
            ["Skills, regulation or segregation of duties may prevent it."], ["Utilisation gap between departments"])

    if ok and cost["by_activity"]:
        top = max(cost["by_activity"], key=lambda r: r["cost"])
        if top["share_pct"] > 25 and top["name"] not in claimed:
            pct = A["cost_reduction_pct"]
            add("Operational cost reduction", f"Review the cost base of {top['name']}", f"{top['name']} accounts for {top['share_pct']:.0f}% of direct cost.",
                [f"{top['events']:,} events, coefficient of variation {top['cv']:.2f}." if top["cv"] is not None else f"{top['events']:,} events."],
                "Compare cost per event across staff, shifts and segments; adopt the best observed practice.", f"{pct:g}% lower unit cost.",
                saving(top["name"], pct), [f"Unit cost falls by {pct:g}%.", realise], "Medium", ["Variation may reflect case mix, not inefficiency."],
                [f"Average cost per {top['name']} event"])

    rank = {"High": 0, "Medium": 1, "Low": 2}
    recs.sort(key=lambda r: (rank[r["priority"]], -(r["annual_savings"] or 0)))
    total = sum(r["annual_savings"] or 0 for r in recs)
    return dict(items=recs, assumptions=A, total_annual_savings=total if ok else None, note=(
        "Savings are estimates built on the listed assumptions. Overlapping spend is counted once. "
        "No implementation cost is assumed; enter yours to see net benefit, ROI and payback."))
