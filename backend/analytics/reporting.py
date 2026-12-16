"""Excel workbook (openpyxl, live formulas) and PDF consulting report (ReportLab, vector charts)."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .ingestion import DATA_DICTIONARY, REQUIRED, neutralise_formula

NAVY, BLUE, TEAL, PALE = "0B1F3A", "2563EB", "0F9D94", "EEF3F9"
MAX_DATA_ROWS = 40_000  # keeps the workbook under the 4.5 MB serverless response limit
MONEY, NUM, INT, PCT = "#,##0.00", "#,##0.00", "#,##0", '0.0"%"'


# ------------------------------------------------------------------ Excel
class _Sheet:
    def __init__(self, wb: Workbook, title: str, heading: str, note: str = ""):
        self.ws = wb.create_sheet(title)
        self.ws.sheet_view.showGridLines = False
        self.ws["A1"] = neutralise_formula(heading)
        self.ws["A1"].font = Font(bold=True, size=14, color=NAVY)
        self.ws["A2"] = neutralise_formula(note)
        self.ws["A2"].font = Font(italic=True, color="5B6B80")
        self.row = 4

    def table(self, headers: list[str], rows: list[list], formats: list[str | None] | None = None, freeze: bool = False) -> int:
        """Write a table; strings starting with '=' are treated as data. Returns the first data row."""
        for j, h in enumerate(headers, 1):
            c = self.ws.cell(self.row, j, h)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY)
            c.alignment = Alignment(wrap_text=True, vertical="center")
        if freeze:
            self.ws.freeze_panes = self.ws.cell(self.row + 1, 1)
            self.ws.auto_filter.ref = f"A{self.row}:{get_column_letter(len(headers))}{self.row + len(rows)}"
        first = self.row + 1
        for i, r in enumerate(rows):
            for j, v in enumerate(r, 1):
                c = self.ws.cell(first + i, j)
                self.put(c, v)
                if formats and formats[j - 1]:
                    c.number_format = formats[j - 1]
        self.row = first + len(rows) + 1
        return first

    @staticmethod
    def put(cell, v) -> None:
        if isinstance(v, _Formula):
            cell.value = v.text
        else:
            cell.value = neutralise_formula(v)

    def line(self, text: str, bold: bool = False) -> None:
        self.ws.cell(self.row, 1, neutralise_formula(text)).font = Font(bold=bold, color=NAVY if bold else "1F2937")
        self.row += 1

    def widths(self, *w: int) -> None:
        for i, v in enumerate(w, 1):
            self.ws.column_dimensions[get_column_letter(i)].width = v


class _Formula:
    """Marks trusted, code-generated formulas. User text can never become one."""

    def __init__(self, text: str):
        self.text = text


F = _Formula


def build_xlsx(r: dict, d: pd.DataFrame, opt: dict | None, sim: dict | None) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    cur, src, cost = r["currency"], r["source"], r["cost"]
    label = "SYNTHETIC DEMONSTRATION DATA" if src.get("synthetic") else "User-uploaded data"

    ex = _Sheet(wb, "Executive Summary", "OPTIMA: Executive summary", f"{label}: {src.get('name', '')}. Amounts in {cur}.")
    k, defs = r["kpis"], r["kpi_definitions"]
    n_rec = len(r["recommendations"]["items"])
    total_f = f"='Cost Breakdown'!B{5 + len(cost['by_activity'])}" if cost["available"] else None
    sav_f = f"=SUM(Recommendations!E5:E{4 + n_rec})" if cost["available"] and n_rec else None
    ex.table(["KPI", "Value", "Unit", "Definition"], [
        ["Total operational cost", F(total_f) if total_f else "not available", cur, defs["total_cost"]],
        ["Average cycle time", k["avg_cycle_h"], "hours", defs["avg_cycle_h"]],
        ["Throughput", k["throughput_per_day"], "cases/day", defs["throughput_per_day"]],
        ["SLA compliance", k["sla_compliance_pct"] if k["sla_compliance_pct"] is not None else "not available", "%", defs["sla_compliance_pct"]],
        ["Rework rate", k["rework_case_rate_pct"], "% of cases", defs["rework_case_rate_pct"]],
        ["Identified bottlenecks", k["bottlenecks"], "activities", defs["bottlenecks"]],
        ["Potential capacity recovery", k["capacity_recovery_h"], "hours/year", defs["capacity_recovery_h"]],
        ["Estimated realizable savings", F(sav_f) if sav_f else "not available", f"{cur}/year", defs["realizable_savings"]],
    ], [None, NUM, None, None])
    ex.line("Data quality", True)
    for t in [f"Quality score {r['quality']['quality_score']}/100; {r['quality']['rows_valid']:,} of {r['quality']['rows_received']:,} rows used."] + \
             [i["message"] for i in r["quality"]["issues"]]:
        ex.line(t)
    ex.widths(32, 18, 14, 100)

    cols = [c for c in DATA_DICTIONARY if c in d] + ["wait_h"]
    vd = _Sheet(wb, "Validated Data", "Validated input data", f"{label}. Duration is an Excel formula. " + (
        f"Only the first {MAX_DATA_ROWS:,} of {len(d):,} rows are listed; every metric uses all rows." if len(d) > MAX_DATA_ROWS else "All validated rows are listed."))
    si, ei, di = (get_column_letter(cols.index(c) + 1) for c in ("start_timestamp", "end_timestamp", "duration_h"))
    frame = d[cols].head(MAX_DATA_ROWS).copy()
    for c in ("start_timestamp", "end_timestamp"):
        frame[c] = frame[c].dt.tz_localize(None).dt.round("ms")
    recs = frame.astype(object).where(frame.notna(), None).to_numpy().tolist()
    dur = cols.index("duration_h")
    for i, row in enumerate(recs):
        row[dur] = F(f"=({ei}{5 + i}-{si}{5 + i})*24")
    for j, c in enumerate(cols):
        if c in ("start_timestamp", "end_timestamp"):
            for row in recs:
                row[j] = row[j].to_pydatetime() if hasattr(row[j], "to_pydatetime") else row[j]
    vd.table(cols, recs, ["yyyy-mm-dd hh:mm:ss" if c.endswith("timestamp") else NUM if c in ("duration_h", "wait_h") else None for c in cols], freeze=True)
    vd.widths(*[20] * len(cols))

    pm = _Sheet(wb, "Process Metrics", "Process metrics", "Durations in hours. Waiting excludes overlapping work.")
    pm.table(["Activity", "Events", "Cases", "Events per case", "Average duration", "Median duration", "Average wait", "Median wait"],
             [[n["id"], n["frequency"], n["cases"], F(f"=B{5 + i}/C{5 + i}"), n["avg_duration_h"], n["median_duration_h"], n["avg_wait_h"], n["median_wait_h"]]
              for i, n in enumerate(sorted(r["process"]["nodes"], key=lambda n: n["mean_position"]))], [None, INT, INT, NUM, NUM, NUM, NUM, NUM])
    pm.line("Transitions", True)
    pm.table(["From", "To", "Frequency", "Average wait", "Median wait", "95th percentile wait"],
             [[e["source"], e["target"], e["frequency"], e["avg_wait_h"], e["median_wait_h"], e["p95_wait_h"]]
              for e in sorted(r["process"]["edges"], key=lambda e: -e["frequency"])], [None, None, INT, NUM, NUM, NUM])
    pm.line("Most common variants", True)
    pm.table(["Variant", "Cases", "Share", "Average cycle"],
             [[v["variant"], v["cases"], v["share_pct"], v["avg_cycle_h"]] for v in r["process"]["variants"]], [None, INT, PCT, NUM])
    pm.widths(42, 30, 12, 14, 16, 16, 14, 14)

    bn = r["bottlenecks"]
    bs = _Sheet(wb, "Bottlenecks", "Bottleneck analysis", bn["caveat"])
    mets = [c["metric"] for c in sorted(bn["items"][0]["components"], key=lambda c: c["metric"])]
    last = get_column_letter(3 + len(mets))
    body = []
    for i, b in enumerate(bn["items"]):
        by = {c["metric"]: c["contribution"] for c in b["components"]}
        body.append([b["activity"], F(f"=SUM(D{5 + i}:{last}{5 + i})"), b["severity"]] + [by[m] for m in mets])
    bs.table(["Activity", "Score (0-100)", "Severity"] + [f"Points: {m}" for m in mets], body, [None, NUM, None] + [NUM] * len(mets))
    bs.widths(34, 14, 18, *[18] * len(mets))

    an = _Sheet(wb, "Anomalies", "Anomaly results", "Statistically unusual events. A flag is a prompt for review, not proof of error.")
    if r["anomalies"]["available"]:
        an.table(["Case", "Activity", "Start", "Score", "Main reason"],
                 [[a["case_id"], a["activity"], a["start"][:19], a["score"], a["reason"]] for a in r["anomalies"]["items"]], [None, None, None, "0.000", None], freeze=True)
    else:
        an.line(r["anomalies"]["reason"])
    an.widths(18, 32, 22, 10, 95)

    cb = _Sheet(wb, "Cost Breakdown", "Cost breakdown", f"Direct cost in {cur}. Basis: {cost.get('basis', 'unavailable')}.")
    if cost["available"]:
        n = len(cost["by_activity"])
        tot = 5 + n
        cb.table(["Activity", "Direct cost", "Of which rework", "First-time cost", "Events", "Cost per event", "Share of total"],
                 [[a["name"], a["cost"], a["rework_cost"], F(f"=B{5 + i}-C{5 + i}"), a["events"], F(f"=B{5 + i}/E{5 + i}"), F(f"=B{5 + i}/B${tot}")]
                  for i, a in enumerate(cost["by_activity"])] +
                 [["Total"] + [F(f"=SUM({c}5:{c}{4 + n})") for c in "BCDE"] + [F(f"=B{tot}/E{tot}"), F(f"=SUM(G5:G{4 + n})")]],
                 [None, MONEY, MONEY, MONEY, INT, MONEY, "0.0%"])
        if cost["by_department"]:
            cb.line("By department", True)
            cb.table(["Department", "Direct cost", "Of which rework"], [[a["name"], a["cost"], a["rework_cost"]] for a in cost["by_department"]], [None, MONEY, MONEY])
        if cost["capacity"]["available"]:
            cb.line("Unused capacity (estimated opportunity value, not cash)", True)
            f0 = cb.row + 1
            cb.table(["Department", "Capacity h", "Busy h", "Hourly cost", "Unused h", "Opportunity value"],
                     [[a["department"], a["capacity_h"], a["busy_h"], a["hourly_cost"], F(f"=MAX(0,B{f0 + i}-C{f0 + i})"), F(f"=E{f0 + i}*D{f0 + i}")]
                      for i, a in enumerate(cost["capacity"]["departments"])], [None, NUM, NUM, MONEY, NUM, MONEY])
    else:
        cb.line(cost["reason"])
    cb.widths(36, 18, 18, 18, 14, 18, 16)

    os_ = _Sheet(wb, "Resource Optimisation", "Resource optimisation", "Mixed-integer programme solved with HiGHS (SciPy).")
    if opt is None:
        os_.line("Not available: " + r["optimisation_inputs"].get("reason", "the model was not run."))
    else:
        os_.line(f"Solver status: {opt['status']}. Proven optimal: {'yes' if opt['proven_optimal'] else 'no'}.", True)
        os_.line(opt["message"])
        if opt["solution"]:
            f0 = os_.row + 1
            rows = opt["solution"]["departments"]
            os_.table(["Department", "Current headcount", "Optimised headcount", "Change", "Assigned h", "Overtime h", "Hourly cost"],
                      [[a["name"], a["current_headcount"], a["optimised_headcount"], F(f"=C{f0 + i}-B{f0 + i}"), a["assigned_h"], a["overtime_h"], a["hourly_cost"]]
                       for i, a in enumerate(rows)], [None, INT, INT, INT, NUM, NUM, MONEY])
            os_.table(["Measure", cur], [["Current capacity cost", opt["current_cost"]], ["Optimised capacity cost", opt["solution"]["cost"]],
                                         ["Change over the period", F(f"=B{os_.row + 1}-B{os_.row + 2}")]], [None, MONEY])
            os_.line(opt["caveat"])
    os_.widths(36, 20, 20, 14, 16, 16, 16)

    sc = _Sheet(wb, "Scenarios", "Scenario comparison (SIMULATED)", "Built from the assumptions entered in the Scenario Simulator. Not a forecast.")
    if sim is None:
        sc.line("No scenario was run. Set assumptions in the Scenario Simulator, then export again.")
    else:
        sc.table(["Scenario", "Annual savings", "Recurring cost", "One-time cost", "Net annual benefit", "First-year net benefit", "ROI, first year", "Payback (months)"],
                 [[x["name"], x["savings"], x["recurring"], x["one_time"], F(f"=B{5 + i}-C{5 + i}"), F(f"=E{5 + i}-D{5 + i}"),
                   F(f'=IF(C{5 + i}+D{5 + i}>0,F{5 + i}/(C{5 + i}+D{5 + i}),"n/a")'),
                   F(f'=IF(D{5 + i}<=0,0,IF(E{5 + i}>0,12*D{5 + i}/E{5 + i},"not repaid"))')] for i, x in enumerate(sim["scenarios"])],
                 [None, MONEY, MONEY, MONEY, MONEY, MONEY, "0.0%", "0.0"])
        mc = sim["monte_carlo"]
        sc.line(f"Monte Carlo: {mc['n']:,} runs, seed {mc['seed']}, first-year net benefit", True)
        sc.table(["Statistic", "Value"], [["Mean", mc["mean"]], ["Median", mc["median"]], ["5th percentile", mc["p5"]], ["95th percentile", mc["p95"]]], [None, MONEY])
        sc.line(f"Probability of a positive net benefit: {100 * mc['prob_positive']:.1f}%")
    sc.widths(26, 18, 18, 18, 20, 22, 16, 18)

    rc = _Sheet(wb, "Recommendations", "Recommendations", r["recommendations"]["note"] + " Blue cells are inputs.")
    body = []
    for i, x in enumerate(r["recommendations"]["items"]):
        q, ic = 5 + i, x["implementation_cost"]
        body.append([x["priority"], x["category"], x["title"], x["problem"], x["annual_savings"], ic["one_time"], ic["recurring"],
                     F(f'=IF(OR(E{q}="",F{q}=""),"enter costs",E{q}-G{q}-F{q})'), F(f'=IF(OR(E{q}="",F{q}="",F{q}+G{q}<=0),"n/a",H{q}/(F{q}+G{q}))'),
                     x["intervention"], " ".join(x["supporting_data"]), " ".join(x["assumptions"]), " ".join(x["risks"]), "; ".join(x["success_metrics"])])
    rc.table(["Priority", "Category", "Recommendation", "Problem", "Annual savings", "One-time cost", "Recurring cost", "First-year net benefit", "ROI, first year",
              "Intervention", "Evidence", "Assumptions", "Risks", "Success metrics"], body, [None] * 4 + [MONEY] * 4 + ["0.0%"] + [None] * 5)
    for row in rc.ws.iter_rows(min_row=5, max_row=4 + n_rec):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for c in row[5:7]:
            c.fill, c.font = PatternFill("solid", fgColor=PALE), Font(color=BLUE)
    rc.widths(10, 22, 34, 44, 16, 16, 16, 18, 12, 48, 60, 48, 44, 36)

    am = _Sheet(wb, "Assumptions & Methodology", "Assumptions and methodology", "Full detail is in METHODOLOGY.md.")
    am.table(["Assumption", "Value (%)"], [[k2.replace("_pct", "").replace("_", " "), v] for k2, v in r["recommendations"]["assumptions"].items()], [None, NUM])
    for t in METHOD:
        am.line(t)
    am.widths(60, 14)

    dd = _Sheet(wb, "Data Dictionary", "Data dictionary")
    dd.table(["Field", "Required", "Present", "Description"], [[f, "yes" if f in REQUIRED else "no", "yes" if f in d and d[f].notna().any() else "no", t]
                                                             for f, t in DATA_DICTIONARY.items()])
    dd.widths(24, 12, 12, 100)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


METHOD = [
    "Waiting time: gap between the latest end of earlier events in the case and the next start; overlaps count once.",
    "Bottleneck score: weighted sum of metrics normalised (min-max) across activities. It is a relative ranking.",
    "Anomalies: Isolation Forest on within-activity robust z-scores of log durations, waits and costs.",
    "Prediction: Random Forest on case prefixes with a chronological split grouped by case, compared with simple baselines.",
    "Optimisation: mixed-integer linear programme with integer headcount, solved by HiGHS.",
    "Savings: annualised addressable direct cost x reduction assumption x realisation factor, before implementation cost.",
    "ROI: first-year net benefit / (one-time + first-year recurring cost). Payback: one-time cost / net annual benefit.",
]


# ------------------------------------------------------------------ PDF
_LATIN = str.maketrans({"→": ">", "≥": ">=", "≤": "<=", "Σ": "sum ", "·": "*", "×": "x", "∈": "in", "₹": "INR ", "–": "-", "—": "-"})


def _t(v) -> str:
    """Escape markup and drop glyphs the built-in PDF fonts cannot draw."""
    return escape(str(v).translate(_LATIN).encode("latin-1", "replace").decode("latin-1"))


def build_pdf(r: dict, opt: dict | None, sim: dict | None) -> bytes:
    navy, blue, grey = colors.HexColor("#" + NAVY), colors.HexColor("#" + BLUE), colors.HexColor("#5B6B80")
    base = ParagraphStyle("b", fontName="Helvetica", fontSize=9.3, leading=13.2, textColor=colors.HexColor("#1F2937"), alignment=TA_LEFT, spaceAfter=5)
    h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=navy, spaceBefore=12, spaceAfter=6, keepWithNext=1)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=10.5, textColor=navy, spaceBefore=6, spaceAfter=3, keepWithNext=1)
    small = ParagraphStyle("s", parent=base, fontSize=8, leading=10.5, spaceAfter=0)
    head = ParagraphStyle("h", parent=small, fontName="Helvetica-Bold", textColor=colors.white)
    note = ParagraphStyle("n", parent=base, fontSize=8, leading=11, textColor=grey)
    W = 174 * mm
    cur, s, cost, bn, pred, recs = r["currency"], r["process"]["summary"], r["cost"], r["bottlenecks"], r["prediction"], r["recommendations"]
    src, q = r["source"], r["quality"]
    story: list = []

    def P(t, st=base):
        story.append(Paragraph(_t(t), st))

    def table(headers, rows, widths):
        tb = Table([[Paragraph(_t(h), head) for h in headers]] + [[Paragraph(_t(c), small) for c in row] for row in rows],
                   colWidths=[w * W for w in widths], repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), navy), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#" + PALE)]),
                                ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")), ("TOPPADDING", (0, 0), (-1, -1), 3),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.extend([tb, Spacer(1, 7)])

    def hbar(title, pairs, fmt="%.0f"):
        pairs = pairs[:10][::-1]
        dr = Drawing(W, 26 + 17 * len(pairs))
        dr.add(String(0, dr.height - 10, _t(title), fontName="Helvetica-Bold", fontSize=9, fillColor=navy))
        c = HorizontalBarChart()
        c.x, c.y, c.width, c.height = 150, 4, W - 205, 17 * len(pairs)
        c.data, c.categoryAxis.categoryNames = [[v for _, v in pairs]], [str(a).translate(_LATIN)[:30] for a, _ in pairs]
        c.bars[0].fillColor, c.bars[0].strokeColor = blue, None
        c.valueAxis.valueMin, c.valueAxis.visible = min(0, *[v for _, v in pairs]), False
        c.categoryAxis.labels.fontSize, c.categoryAxis.strokeColor, c.barWidth, c.groupSpacing = 8, None, 8, 5
        c.barLabels.fontSize, c.barLabelFormat, c.barLabels.nudge = 7.5, fmt, 18
        dr.add(c)
        story.append(KeepTogether([dr, Spacer(1, 8)]))

    def hist(title, bins, unit):
        dr = Drawing(W, 130)
        dr.add(String(0, 119, _t(title), fontName="Helvetica-Bold", fontSize=9, fillColor=navy))
        c = VerticalBarChart()
        c.x, c.y, c.width, c.height = 32, 24, W - 45, 86
        c.data = [[b["count"] for b in bins]]
        step = max(1, len(bins) // 8)
        c.categoryAxis.categoryNames = [f"{b['x0']:,.0f}" if i % step == 0 else "" for i, b in enumerate(bins)]
        c.bars[0].fillColor, c.bars[0].strokeColor, c.groupSpacing = colors.HexColor("#" + TEAL), None, 1
        c.valueAxis.valueMin, c.valueAxis.labels.fontSize, c.categoryAxis.labels.fontSize = 0, 7, 7
        dr.add(c)
        dr.add(String(W / 2, 4, _t(unit), fontName="Helvetica", fontSize=7.5, fillColor=grey, textAnchor="middle"))
        story.append(KeepTogether([dr, Spacer(1, 8)]))

    money = lambda v: "n/a" if v is None else f"{cur} {v:,.0f}"  # noqa: E731
    top = bn["items"][0]
    synthetic = src.get("synthetic")
    P("OPTIMA", ParagraphStyle("t", parent=h1, fontSize=24, leading=28, spaceBefore=0, spaceAfter=0))
    P("Process diagnostic report", ParagraphStyle("t2", parent=base, fontSize=13, leading=17, textColor=blue))
    P(f"{src.get('name', 'Event log')} | {q['date_range'][0][:10]} to {q['date_range'][1][:10]} | generated {datetime.now(timezone.utc):%d %b %Y}", note)
    if synthetic:
        P("SYNTHETIC DEMONSTRATION DATA. Findings do not describe any real organisation.", ParagraphStyle("w", parent=base, fontName="Helvetica-Bold", textColor=colors.HexColor("#B45309")))

    P("1. Executive summary", h1)
    P(f"{top['activity']} is the most constrained step in this process, with a bottleneck score of {top['score']:.0f} out of 100. Cases wait a median of "
      f"{top['median_wait_h']:.1f} hours before it, and it is the largest time contributor in {100 * top['critical_share']:.0f}% of cases.")
    P(f"The average case takes {s['avg_cycle_h']:.1f} elapsed hours, of which {s['avg_active_h']:.1f} are active work. {s['rework_case_rate_pct']:.1f}% of cases contain rework" +
      (f" and {s['sla']['compliance_pct']:.1f}% meet their SLA." if s["sla"]["available"] else ". No SLA data was supplied."))
    if recs["total_annual_savings"] is not None:
        P(f"The {len(recs['items'])} recommendations carry an estimated realisable saving of {money(recs['total_annual_savings'])} a year before implementation cost. "
          "This rests on the assumptions in section 12.")
    table(["Measure", "Value"], [["Total operational cost", money(r["kpis"]["total_cost"])], ["Average cycle time", f"{s['avg_cycle_h']:.1f} h"],
                                 ["Throughput", f"{s['throughput_per_day']:.1f} cases per day"],
                                 ["SLA compliance", f"{s['sla']['compliance_pct']:.1f}%" if s["sla"]["available"] else "n/a"],
                                 ["Cases with rework", f"{s['rework_case_rate_pct']:.1f}%"], ["Medium and high bottlenecks", r["kpis"]["bottlenecks"]]], [0.5, 0.5])

    P("2. Business context", h1)
    depts = r["filter_options"]["departments"]
    P(f"The analysis covers {s['cases']:,} cases and {s['events']:,} events across {s['activities']} activities" +
      (f" and {len(depts)} departments ({', '.join(depts[:8])})" if depts else "") + f" over {s['span_days']:.0f} days.")
    active = {k: v for k, v in r["filters"].items() if v}
    P("Filters applied: " + (", ".join(f"{k} = {v}" for k, v in active.items()) if active else "none; the full log was analysed."))

    P("3. Data quality assessment", h1)
    P(f"{q['rows_valid']:,} of {q['rows_received']:,} rows were usable (quality score {q['quality_score']} out of 100). {q['timezone']}")
    for i in q["issues"]:
        P("- " + i["message"])
    if not q["issues"]:
        P("No validation issues were found.")
    if q["optional_fields_absent"]:
        P("Fields not supplied: " + ", ".join(q["optional_fields_absent"]) + ".")

    P("4. Process overview", h1)
    cx = r["process"]["complexity"]
    P(f"{cx['variants']} variants were found. The five most common cover {cx['top5_variant_coverage_pct']:.0f}% of cases. The main path is: {r['process']['variants'][0]['variant']}.")
    hist("Distribution of case cycle time", r["process"]["cycle_histogram"], "cycle time (hours)")
    table(["Activity", "Events", "Median work (h)", "Median wait (h)"], [[n["id"], f"{n['frequency']:,}", f"{n['median_duration_h']:.2f}", f"{n['median_wait_h']:.2f}"]
                                                                       for n in sorted(r["process"]["nodes"], key=lambda n: n["mean_position"])[:18]], [0.46, 0.16, 0.19, 0.19])

    P("5. Identified bottlenecks", h1)
    hbar("Bottleneck score (0-100)", [(b["activity"], b["score"]) for b in bn["items"]])
    for b in bn["items"][:3]:
        P(f"{b['activity']} ({b['severity']})", h2)
        P(" ".join(b["evidence"]))
        P("Main score drivers: " + ", ".join(f"{c['label']} ({c['contribution']:.0f} points)" for c in b["components"][:3]) + ".")
    P(bn["caveat"], note)

    P("6. Financial impact", h1)
    if cost["available"]:
        P(f"Direct cost was {money(cost['total_cost'])} over the period, or {money(cost['cost_per_case'])} per case. Rework accounts for {money(cost['rework_cost'])} ({cost['rework_share_pct']:.1f}%). "
          f"Cost data covers {cost['coverage_pct']:.0f}% of events.")
        hbar(f"Direct cost by activity ({cur})", [(a["name"], a["cost"]) for a in cost["by_activity"]], "%.0f")
        if cost["capacity"]["available"]:
            P(f"Unused recorded capacity has an estimated opportunity value of {money(cost['capacity']['unused_capacity_cost'])}. {cost['capacity']['note']}")
        P(cost["delay"]["note"], note)
    else:
        P(cost["reason"])

    P("7. Predictive analytics", h1)
    if pred["available"]:
        g, sp = pred["regression"], pred["split"]
        P(f"Models were trained on {sp['train_cases']:,} earlier cases and tested on {sp['test_cases']:,} later cases. Remaining time is predicted with a mean absolute error of "
          f"{g['metrics']['mae']:.1f} hours, {g['mae_improvement_vs_best_baseline_pct']:.0f}% better than the activity-average baseline. Confidence: {g['confidence']}.")
        table(["Remaining time model", "MAE (h)", "RMSE (h)", "R-squared"], [[x["name"], f"{x['mae']:.1f}", f"{x['rmse']:.1f}", f"{x['r2']:.2f}"]
                                                                          for x in [dict(name=g["model"], **g["metrics"])] + g["baselines"]], [0.46, 0.18, 0.18, 0.18])
        c = pred["classification"]
        if c["available"]:
            m = c["metrics"]
            P(f"SLA breach prediction: precision {m['precision']:.2f}, recall {m['recall']:.2f}, F1 {m['f1']:.2f}" + (f", ROC-AUC {m['roc_auc']:.2f}" if m["roc_auc"] is not None else "") +
              f". Always predicting the majority class gives an F1 of {c['baseline']['f1']:.2f}. Confidence: {c['confidence']}.")
        else:
            P("SLA breach prediction was not trained. " + c["reason"])
    else:
        P(pred["reason"])
    an = r["anomalies"]
    if an["available"]:
        P(f"{an['anomalies']:,} of {an['events_scored']:,} events were flagged as unusual. The strongest examples:")
        table(["Case", "Activity", "Why it was flagged"], [[a["case_id"], a["activity"], a["reason"]] for a in an["items"][:5]], [0.17, 0.25, 0.58])
    else:
        P("Anomaly detection was not run. " + an["reason"])

    P("8. Optimisation opportunities", h1)
    if opt is None:
        P(r["optimisation_inputs"].get("reason", "The optimisation model was not run."))
    elif opt["solution"] is None:
        P(f"Solver status: {opt['status']}. {opt['message']} No allocation is reported.")
    else:
        so = opt["solution"]
        P(f"Solver status: {opt['status']}{' (proven optimal for the stated model)' if opt['proven_optimal'] else ' (a feasible solution, not proven optimal)'}. Paid capacity cost over the period moves from "
          f"{money(opt['current_cost'])} to {money(so['cost'])}.")
        table(["Department", "Current staff", "Optimised staff", "Overtime (h)", "Utilisation after"],
              [[a["name"], a["current_headcount"], a["optimised_headcount"], f"{a['overtime_h']:.0f}", f"{100 * a['optimised_utilisation']:.0f}%" if a["optimised_utilisation"] is not None else "n/a"]
               for a in so["departments"]], [0.36, 0.16, 0.16, 0.16, 0.16])
        P(opt["caveat"], note)
    if sim:
        mc = sim["monte_carlo"]
        P("Simulated scenarios", h2)
        table(["Scenario (simulated)", "Annual savings", "First-year net benefit", "Payback"],
              [[x["name"], money(x["savings"]), money(x["first_year_net"]),
                "n/a" if x["name"] == "Baseline" else "not repaid" if x["business_case"]["payback_months"] is None else f"{x['business_case']['payback_months']:.1f} months"]
               for x in sim["scenarios"]], [0.31, 0.23, 0.26, 0.2])
        hist(f"Simulated first-year net benefit, {mc['n']:,} runs", mc["histogram"], cur)
        P(f"Median {money(mc['median'])}; 5th to 95th percentile {money(mc['p5'])} to {money(mc['p95'])}; probability of a positive result {100 * mc['prob_positive']:.0f}%. {sim['disclaimer']}")

    P("9. Recommended interventions", h1)
    for i, x in enumerate(recs["items"], 1):
        bc, ic = x["business_case"], x["implementation_cost"]
        P(f"{i}. {x['title']} ({x['priority']} priority)", h2)
        P(f"{x['problem']} {x['intervention']}")
        P("Evidence: " + " ".join(x["supporting_data"]))
        P("Impact: " + x["estimated_impact"] + (f" Estimated saving {money(x['annual_savings'])} a year." if x["annual_savings"] is not None else " No saving is claimed."))
        P(f"Implementation cost: {money(ic['one_time'])} one-time, {money(ic['recurring'] or 0)} a year. First-year net benefit: {money(bc['first_year_net_benefit']) if bc else 'n/a'}."
          if ic["supplied"] else "Implementation cost: not supplied, so net benefit is not calculated.")
        P("Assumptions: " + " ".join(x["assumptions"]) + " Risks: " + " ".join(x["risks"]) + " Track: " + "; ".join(x["success_metrics"]) + ".", note)
    if not recs["items"]:
        P("No rule was triggered by this dataset.")

    P("10. Implementation roadmap", h1)
    P("Sequence follows recommendation priority. Timings are indicative and need validation with process owners.")
    hi, me = [x["title"] for x in recs["items"] if x["priority"] == "High"], [x["title"] for x in recs["items"] if x["priority"] != "High"]
    table(["Phase", "Actions"], [["Weeks 1-4: validate", f"Confirm findings on {top['activity']} with its owners; agree baselines and implementation costs."],
                                 ["Months 2-3: pilot", "; ".join(hi) or "No high-priority action."], ["Months 4-6: extend", "; ".join(me) or "No further action."],
                                 ["After month 6: review", "Re-run this analysis on new data and compare cycle time, SLA compliance and rework with the figures above."]], [0.26, 0.74])

    P("11. Risks and limitations", h1)
    lim = ["Results describe recorded events only. Work that is not logged is invisible.", "Cycle and waiting times are elapsed calendar hours, so nights and weekends are included.",
           "All cases in the log are treated as complete.", f"Utilisation assumes {r['hours_per_day']:g} working hours a day, 5 days a week."] + (pred.get("limitations", []) if pred["available"] else [])
    for t in lim:
        P("- " + t)

    P("12. Methodology and assumptions", h1)
    for t in METHOD:
        P("- " + t)
    table(["Assumption", "Value"], [[k.replace("_pct", "").replace("_", " "), f"{v:g}%"] for k, v in recs["assumptions"].items()], [0.6, 0.4])

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(grey)
        canvas.drawString(18 * mm, 10 * mm, "OPTIMA process diagnostic" + (" | synthetic demonstration data" if synthetic else ""))
        canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=17 * mm, bottomMargin=18 * mm,
                      title="OPTIMA process diagnostic report", author="OPTIMA").build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
