"""OPTIMA synthetic event-log generator.

Generates four SYNTHETIC enterprise event logs (no real data) with:
  * multiple departments and finite employee pools (real queueing / contention)
  * lognormal processing times, hand-off delays, business-hour calendars
  * rework loops, parallel activities, seasonal demand, SLA violations
  * deliberately injected anomalies (ground truth written separately)

Reproducible: every dataset uses a fixed numpy seed.

Usage:  python datasets/generate_datasets.py
Outputs (in datasets/): <name>.csv, <name>.xlsx, ground_truth/<name>_anomalies.csv, manifest.json
"""
from __future__ import annotations

import heapq
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
START = datetime(2024, 1, 1)
DAYS = 366

# step: dept, median hours, sigma (lognormal), hourly rate, non-labour cost, handoff median hours,
#       next: [(step, prob)], rework: bool, parallel: [steps run concurrently before `next`]
SPECS = {
    "banking_loan_approval": {
        "label": "Banking - Loan approval (synthetic)",
        "seed": 11, "per_weekday": 5.0, "calendar": "office", "sla_hours": 120,
        "month_mult": [0.9, 0.9, 1.0, 1.0, 1.0, 1.0, 0.95, 0.9, 1.05, 1.1, 1.2, 1.35],
        "depts": {"Front Office": (3, "FO"), "Operations": (3, "OP"), "Risk & Compliance": (3, "RC"),
                  "Underwriting": (5, "UW"), "Credit Committee": (2, "CC"), "Treasury": (2, "TR")},
        "start": "Application Received",
        "steps": {
            "Application Received": dict(d="Front Office", h=0.4, s=0.3, r=32, m=0, ho=0.2, n=[("Document Verification", 1)]),
            "Document Verification": dict(d="Operations", h=1.2, s=0.4, r=28, m=0, ho=1.5, n=[("KYC and Credit Check", 1)]),
            "KYC and Credit Check": dict(d="Risk & Compliance", h=0.5, s=0.3, r=45, m=4, ho=0.5,
                                         par=["KYC Verification", "Credit Assessment"], n=[("Underwriting", 1)]),
            "KYC Verification": dict(d="Risk & Compliance", h=1.1, s=0.4, r=45, m=6, ho=0.8, n=[]),
            "Credit Assessment": dict(d="Underwriting", h=1.8, s=0.5, r=52, m=12, ho=1.0, n=[]),
            "Underwriting": dict(d="Underwriting", h=2.2, s=0.45, r=52, m=0, ho=2.0,
                                 n=[("Request Additional Documents", 0.17), ("Manager Approval", 0.83)]),
            "Request Additional Documents": dict(d="Front Office", h=0.8, s=0.4, r=32, m=0, ho=10, rework=True,
                                                 n=[("Document Verification", 1)]),
            "Manager Approval": dict(d="Credit Committee", h=1.9, s=0.5, r=85, m=0, ho=6,
                                     n=[("Underwriting", 0.06), ("Offer Generation", 0.94)]),
            "Offer Generation": dict(d="Operations", h=0.7, s=0.3, r=28, m=2, ho=1.0, n=[("Disbursement", 1)]),
            "Disbursement": dict(d="Treasury", h=0.6, s=0.3, r=40, m=1, ho=2.0, n=[]),
        },
        "segments": ["Retail", "SME", "Corporate"], "value": (8000, 1.1), "priorities": [0.6, 0.3, 0.1],
    },
    "manufacturing_production": {
        "label": "Manufacturing - Production order (synthetic)",
        "seed": 22, "per_weekday": 6.0, "calendar": "shift", "sla_hours": 96,
        "month_mult": [0.95, 1.0, 1.05, 1.0, 0.95, 0.9, 0.8, 0.85, 1.05, 1.15, 1.2, 1.1],
        "depts": {"Planning": (2, "PL"), "Machining": (4, "MC"), "Assembly": (4, "AS"),
                  "Quality Assurance": (2, "QA"), "Packaging": (3, "PK"), "Logistics": (2, "LG")},
        "start": "Order Release",
        "steps": {
            "Order Release": dict(d="Planning", h=0.5, s=0.3, r=36, m=0, ho=0.5, n=[("Material Preparation", 1)]),
            "Material Preparation": dict(d="Planning", h=1.5, s=0.4, r=30, m=60, ho=3.0, n=[("CNC Machining", 1)]),
            "CNC Machining": dict(d="Machining", h=3.2, s=0.45, r=38, m=90, ho=2.5, n=[("Assembly", 1)]),
            "Assembly": dict(d="Assembly", h=2.6, s=0.4, r=30, m=40, ho=2.0, n=[("Quality Inspection", 1)]),
            "Quality Inspection": dict(d="Quality Assurance", h=1.4, s=0.35, r=42, m=5, ho=3.5,
                                       n=[("Rework Station", 0.14), ("Packaging", 0.86)]),
            "Rework Station": dict(d="Assembly", h=1.8, s=0.5, r=30, m=25, ho=4.0, rework=True,
                                   n=[("Quality Inspection", 1)]),
            "Packaging": dict(d="Packaging", h=0.8, s=0.3, r=24, m=12, ho=1.0, n=[("Dispatch", 1)]),
            "Dispatch": dict(d="Logistics", h=0.6, s=0.35, r=26, m=18, ho=3.0, n=[]),
        },
        "segments": ["OEM", "Distributor", "Direct"], "value": (12000, 0.9), "priorities": [0.65, 0.25, 0.1],
    },
    "procurement_purchasing": {
        "label": "Procurement - Purchase-to-pay (synthetic)",
        "seed": 33, "per_weekday": 6.5, "calendar": "office", "sla_hours": 160,
        "month_mult": [1.1, 0.95, 1.2, 1.0, 0.9, 1.1, 0.85, 0.85, 1.05, 1.0, 1.1, 1.3],
        "depts": {"Requesting Units": (4, "RQ"), "Procurement": (3, "PR"), "Finance Approvals": (2, "FA"),
                  "Warehouse": (3, "WH"), "Accounts Payable": (3, "AP")},
        "start": "Purchase Requisition",
        "steps": {
            "Purchase Requisition": dict(d="Requesting Units", h=0.5, s=0.4, r=30, m=0, ho=0.3, n=[("Requisition Review", 1)]),
            "Requisition Review": dict(d="Procurement", h=0.9, s=0.4, r=34, m=0, ho=3.0,
                                       n=[("Requisition Correction", 0.12), ("Budget Approval", 0.88)]),
            "Requisition Correction": dict(d="Requesting Units", h=0.7, s=0.4, r=30, m=0, ho=9, rework=True,
                                           n=[("Requisition Review", 1)]),
            "Budget Approval": dict(d="Finance Approvals", h=1.0, s=0.5, r=58, m=0, ho=7, n=[("Purchase Order Creation", 1)]),
            "Purchase Order Creation": dict(d="Procurement", h=0.8, s=0.3, r=34, m=0, ho=1.0, n=[("Goods Receipt", 1)]),
            "Goods Receipt": dict(d="Warehouse", h=1.1, s=0.5, r=24, m=0, ho=24, n=[("Invoice Matching", 1)]),
            "Invoice Matching": dict(d="Accounts Payable", h=0.9, s=0.45, r=29, m=0, ho=3.0,
                                     n=[("Invoice Dispute Resolution", 0.15), ("Payment", 0.85)]),
            "Invoice Dispute Resolution": dict(d="Procurement", h=1.6, s=0.5, r=34, m=0, ho=12, rework=True,
                                               n=[("Invoice Matching", 1)]),
            "Payment": dict(d="Accounts Payable", h=0.4, s=0.3, r=29, m=1.5, ho=2.0, n=[]),
        },
        "segments": ["Direct materials", "Indirect", "Services"], "value": (4500, 1.2), "priorities": [0.7, 0.22, 0.08],
    },
    "insurance_claim_processing": {
        "label": "Insurance - Claim processing (synthetic)",
        "seed": 44, "per_weekday": 6.0, "calendar": "office", "sla_hours": 100,
        "month_mult": [1.2, 1.1, 0.95, 0.9, 0.9, 0.95, 1.0, 1.15, 1.1, 0.95, 0.9, 1.0],
        "depts": {"Claims Intake": (3, "CI"), "Claims Assessment": (4, "CA"), "Fraud Investigation": (2, "FI"),
                  "Legal": (1, "LG"), "Settlement": (3, "ST")},
        "start": "Claim Registered",
        "steps": {
            "Claim Registered": dict(d="Claims Intake", h=0.4, s=0.3, r=27, m=0, ho=0.3, n=[("Coverage Verification", 1)]),
            "Coverage Verification": dict(d="Claims Intake", h=0.8, s=0.4, r=27, m=0, ho=1.5,
                                          n=[("Claim Assessment", 0.9), ("Fraud Screening", 0.1)]),
            "Claim Assessment": dict(d="Claims Assessment", h=2.4, s=0.5, r=46, m=0, ho=3.0,
                                     n=[("Additional Information Request", 0.2), ("Fraud Screening", 0.08),
                                        ("Settlement Approval", 0.72)]),
            "Additional Information Request": dict(d="Claims Intake", h=0.6, s=0.4, r=27, m=0, ho=18, rework=True,
                                                   n=[("Claim Assessment", 1)]),
            "Fraud Screening": dict(d="Fraud Investigation", h=3.0, s=0.5, r=60, m=15, ho=8,
                                    n=[("Legal Review", 0.25), ("Settlement Approval", 0.75)]),
            "Legal Review": dict(d="Legal", h=2.8, s=0.5, r=90, m=0, ho=16, n=[("Settlement Approval", 1)]),
            "Settlement Approval": dict(d="Claims Assessment", h=0.9, s=0.4, r=46, m=0, ho=4.0, n=[("Payout", 1)]),
            "Payout": dict(d="Settlement", h=0.5, s=0.3, r=31, m=1, ho=2.0, n=[]),
        },
        "segments": ["Motor", "Property", "Health"], "value": (3500, 1.3), "priorities": [0.6, 0.3, 0.1],
    },
}


def next_available(t: datetime, calendar: str) -> datetime:
    """Push t to the next working instant for the calendar."""
    if calendar == "shift":  # Mon-Fri, 06:00-22:00
        while True:
            if t.weekday() >= 5:
                t = (t + timedelta(days=7 - t.weekday())).replace(hour=6, minute=0, second=0)
            elif t.hour < 6:
                t = t.replace(hour=6, minute=0, second=0)
            elif t.hour >= 22:
                t = (t + timedelta(days=1)).replace(hour=6, minute=0, second=0)
            else:
                return t
    while True:
        if t.weekday() >= 5:
            t = (t + timedelta(days=7 - t.weekday())).replace(hour=8, minute=0, second=0)
        elif t.hour < 8:
            t = t.replace(hour=8, minute=0, second=0)
        elif t.hour >= 18:
            t = (t + timedelta(days=1)).replace(hour=8, minute=0, second=0)
        else:
            return t


def generate(name: str, spec: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(spec["seed"])
    cal = spec["calendar"]
    free: dict[str, datetime] = {}
    emp_by_dept: dict[str, list[str]] = {}
    for dept, (n, code) in spec["depts"].items():
        emp_by_dept[dept] = [f"{code}-{i + 1:02d}" for i in range(n)]
        for e in emp_by_dept[dept]:
            free[e] = START
    # Hourly-rate individuality (seniority) so cost varies between employees
    rate_adj = {e: float(rng.uniform(0.92, 1.12)) for es in emp_by_dept.values() for e in es}

    # arrivals
    arrivals: list[datetime] = []
    for d in range(DAYS):
        day = START + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        lam = spec["per_weekday"] * spec["month_mult"][day.month - 1] * (1.15 if day.weekday() == 0 else 1.0)
        for _ in range(int(rng.poisson(lam))):
            lo, hi = (8, 17) if cal == "office" else (6, 21)
            arrivals.append(day + timedelta(hours=float(rng.uniform(lo, hi))))
    arrivals.sort()

    rows: list[dict] = []
    anomalies: list[dict] = []

    # Event-driven simulation: work items are served first-come-first-served in order of READY time,
    # so an employee is never reserved for future work while earlier work is waiting.
    queue: list[tuple[datetime, int, int, str]] = []
    cases: list[dict] = []
    counter = 0

    def push(case_no: int, step_name: str, t: datetime) -> None:
        nonlocal counter
        st = spec["steps"][step_name]
        if step_name != spec["start"]:
            t = t + timedelta(hours=float(rng.lognormal(np.log(max(st["ho"], 0.01)), 0.6)))
        heapq.heappush(queue, (t, counter, case_no, step_name))
        counter += 1

    def advance(case_no: int, step_name: str, t: datetime) -> None:
        """Choose the successor of a finished step; a step with `par` only forks and joins its branches."""
        nxt = spec["steps"][step_name]["n"]
        if not nxt:
            return
        p = np.array([x[1] for x in nxt], dtype=float)
        target = nxt[int(rng.choice(len(nxt), p=p / p.sum()))][0]
        branches = spec["steps"][target].get("par")
        if branches:
            cases[case_no]["join"] = dict(step=target, left=len(branches), end=t)
            for br in branches:
                push(case_no, br, t)
        else:
            push(case_no, target, t)

    for i, arr in enumerate(arrivals):
        seg = str(rng.choice(spec["segments"]))
        pr = str(rng.choice(["Normal", "Medium", "High"], p=spec["priorities"]))
        cases.append(dict(id=f"{name[:3].upper()}-{i + 1:05d}", priority=pr, segment=seg,
                          scale=[0.9, 1.0, 1.15][spec["segments"].index(seg)], seen={}, join=None,
                          value=round(float(rng.lognormal(np.log(spec["value"][0]), spec["value"][1])), 2),
                          sla=spec["sla_hours"] * (0.75 if pr == "High" else 1.0),
                          status="Rejected" if name in ("banking_loan_approval", "insurance_claim_processing")
                          and rng.random() < 0.05 else "Completed"))
        push(i, spec["start"], arr)

    while queue:
        ready, _, case_no, step_name = heapq.heappop(queue)
        case, st = cases[case_no], spec["steps"][step_name]
        emp = min(emp_by_dept[st["d"]], key=lambda e: free[e])
        start = next_available(max(ready, free[emp]), cal)
        dur_h = float(rng.lognormal(np.log(st["h"]), st["s"])) * case["scale"] * (0.9 if case["priority"] == "High" else 1.0)
        injected = str(rng.choice(["duration", "cost", "both"])) if rng.random() < 0.012 else None
        if injected in ("duration", "both"):
            dur_h *= float(rng.uniform(6, 14))
        end = start + timedelta(hours=dur_h)
        free[emp] = end
        rate = st["r"] * rate_adj[emp]
        cost = rate * dur_h + st["m"] * float(rng.lognormal(0, 0.25))
        if injected in ("cost", "both"):
            cost *= float(rng.uniform(4, 9))
        case["seen"][step_name] = case["seen"].get(step_name, 0) + 1
        rows.append(dict(case_id=case["id"], activity=step_name, start_timestamp=start, end_timestamp=end,
                         department=st["d"], employee_id=emp,
                         resource_id=f"{st['d'][:3].upper()}-SYS-{int(rng.integers(1, 4))}",
                         processing_cost=round(cost, 2), hourly_resource_cost=round(rate, 2),
                         priority=case["priority"], status=case["status"], sla_hours=case["sla"],
                         transaction_value=case["value"], rework_flag=bool(st.get("rework") or case["seen"][step_name] > 1),
                         customer_segment=case["segment"]))
        if injected:
            anomalies.append(dict(case_id=case["id"], activity=step_name, start_timestamp=start, kind=injected))
        join = case["join"]
        if join and step_name in spec["steps"][join["step"]]["par"]:
            join["left"] -= 1
            join["end"] = max(join["end"], end)
            if join["left"] == 0:
                case["join"] = None
                advance(case_no, join["step"], join["end"])
        else:
            advance(case_no, step_name, end)

    df = pd.DataFrame(rows)
    df = df.sort_values(["start_timestamp", "case_id"]).reset_index(drop=True)
    for c in ("start_timestamp", "end_timestamp"):
        df[c] = df[c].dt.floor("s").dt.strftime("%Y-%m-%d %H:%M:%S")
    gt = pd.DataFrame(anomalies)
    if len(gt):
        gt["start_timestamp"] = gt["start_timestamp"].dt.floor("s").dt.strftime("%Y-%m-%d %H:%M:%S")
    return df, gt


def main() -> None:
    (OUT / "ground_truth").mkdir(exist_ok=True)
    manifest = []
    for name, spec in SPECS.items():
        df, gt = generate(name, spec)
        df.to_csv(OUT / f"{name}.csv", index=False)
        with pd.ExcelWriter(OUT / f"{name}.xlsx", engine="openpyxl") as xw:
            df.to_excel(xw, index=False, sheet_name="event_log")
            pd.DataFrame({"note": [f"SYNTHETIC DEMONSTRATION DATA - {spec['label']}. Not real business data.",
                                   "Generated by datasets/generate_datasets.py with a fixed random seed."]}
                         ).to_excel(xw, index=False, sheet_name="README")
        gt.to_csv(OUT / "ground_truth" / f"{name}_anomalies.csv", index=False)
        manifest.append(dict(id=name, label=spec["label"], synthetic=True, events=int(len(df)),
                             cases=int(df.case_id.nunique()), seed=spec["seed"], injected_anomalies=int(len(gt)),
                             csv=f"{name}.csv", xlsx=f"{name}.xlsx"))
        print(f"{name}: {len(df)} events, {df.case_id.nunique()} cases, {len(gt)} injected anomalies")
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
