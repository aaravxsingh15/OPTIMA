"""Calculation tests. Expected values are worked out by hand on tiny logs wherever possible."""
import io
import math

import numpy as np
import pandas as pd
import pytest

from analytics import anomaly_detection, bottlenecks, cost_engine, ingestion, optimization, pipeline, prediction, process_mining, recommendations, simulation
from analytics.ingestion import IngestionError


def log(rows, cols=("case_id", "activity", "start_timestamp", "end_timestamp"), **extra):
    df = pd.DataFrame(rows, columns=list(cols)).assign(**extra)
    return ingestion.prepare(df, {c: c for c in df.columns})


def T(h, m=0, day=1):
    return f"2024-03-{day:02d} {h:02d}:{m:02d}:00"


def mined(p):
    d = process_mining.enrich(p.df)
    return d, process_mining.case_table(d)


@pytest.fixture(scope="module")
def bank():
    with open("datasets/banking_loan_approval.csv", "rb") as fh:
        return ingestion.load_dataframe(fh.read(), "b.csv")[0]


@pytest.fixture(scope="module")
def result(bank):
    return pipeline.run(bank, {}, dict(synthetic=True, name="bank"))


# ---------------------------------------------------------------- ingestion
def test_missing_required_mapping():
    with pytest.raises(IngestionError, match="end_timestamp"):
        ingestion.load_dataframe(b"case_id,activity,start_timestamp\n1,A,2024-01-01\n", "x.csv")


@pytest.mark.parametrize("content,name", [(b"", "a.csv"), (b"hello", "a.exe"), (b"not a zip", "a.xlsx"), (b"a,b\n", "a.csv")])
def test_invalid_files(content, name):
    with pytest.raises(IngestionError):
        ingestion.read_upload(content, name)


def test_size_and_row_limits(monkeypatch):
    with pytest.raises(IngestionError, match="limit"):
        ingestion.read_upload(b"x" * (ingestion.MAX_UPLOAD_BYTES + 1), "a.csv")
    monkeypatch.setattr(ingestion, "MAX_ROWS", 1)
    with pytest.raises(IngestionError, match="rows"):
        ingestion.read_upload(b"a,b\n1,2\n3,4\n", "a.csv")


def test_bad_rows_are_excluded_not_repaired():
    p = log([["1", "A", T(9), T(10)], ["1", "B", None, T(11)], ["1", "C", T(12), T(11)], ["1", "A", T(9), T(10)],
             [None, "D", T(9), T(10)], ["2", "A", "garbage", T(10)]])
    assert len(p.df) == 1 and p.df["activity"].tolist() == ["A"]
    codes = {i["code"]: i["count"] for i in p.quality["issues"]}
    assert (codes["missing_timestamps"], codes["negative_duration"], codes["duplicates"], codes["missing_keys"]) == (2, 1, 1, 1)
    assert p.quality["rows_excluded"] == 5


def test_missing_optional_stays_missing():
    p = log([["1", "A", T(9), T(10)], ["1", "B", T(10), T(11)]], processing_cost=[10, None])
    assert p.df["processing_cost"].isna().sum() == 1 and p.quality["missing_values"]["processing_cost"] == 1


def test_timezones_normalised_to_utc():
    p = log([["1", "A", "2024-03-01T09:00:00+05:30", "2024-03-01T05:30:00Z"]])
    assert p.df["duration_h"].iat[0] == pytest.approx(2.0)


def test_case_id_variants_merged():
    p = log([["ab1 ", "A", T(9), T(10)], ["AB1", "B", T(10), T(11)]])
    assert p.df["case_id"].nunique() == 1 and any(i["code"] == "case_id_variants" for i in p.quality["issues"])


def test_column_suggestion():
    m = ingestion.suggest_mapping(["Case Number", "Task", "Started At", "End Time", "Dept"])
    assert (m["case_id"], m["activity"], m["start_timestamp"], m["end_timestamp"], m["department"]) == (
        "Case Number", "Task", "Started At", "End Time", "Dept")


def test_xlsx_roundtrip_and_formula_neutralised():
    df = pd.DataFrame([["1", "A", T(9), T(10)], ["1", "=1+1", T(10), T(11)]], columns=ingestion.REQUIRED)
    b = io.BytesIO()
    df.to_excel(b, index=False)
    p, _ = ingestion.load_dataframe(b.getvalue(), "a.xlsx")
    # A live formula in an upload is never evaluated: it reads as missing and the row is reported.
    assert p.df["activity"].tolist() == ["A"] and p.quality["rows_excluded"] == 1
    for bad in ("=1+1", "+1", "-1", "@x"):
        assert ingestion.neutralise_formula(bad) == "'" + bad
    assert ingestion.neutralise_formula(-5) == -5 and ingestion.neutralise_formula("ok") == "ok"


# ---------------------------------------------------------------- process mining
def test_waiting_and_cycle_time():
    _, c = mined(log([["1", "A", T(9), T(10)], ["1", "B", T(12), T(13)]]))
    r = c.iloc[0]
    assert (r.cycle_h, r.active_h, r.wait_h) == pytest.approx((4, 2, 2))


def test_overlaps_not_double_counted():
    # A 9-12, B 10-11 (inside A), C 11-13 (partly), D 15-16  => active 4+1, wait 2, cycle 7
    d, c = mined(log([["1", "A", T(9), T(12)], ["1", "B", T(10), T(11)], ["1", "C", T(11), T(13)], ["1", "D", T(15), T(16)]]))
    assert (c.iloc[0].active_h, c.iloc[0].wait_h, c.iloc[0].cycle_h) == pytest.approx((5, 2, 7))
    assert d["overlaps_previous"].tolist() == [False, True, True, False]


def test_identity_holds_on_real_sized_log(bank):
    _, c = mined(bank)
    assert np.allclose(c["active_h"] + c["wait_h"], c["cycle_h"], atol=1e-6)


def test_graph_variants_rework():
    d, c = mined(log([["1", "A", T(9), T(10)], ["1", "B", T(10), T(11)], ["1", "A", T(12), T(13)], ["1", "B", T(14), T(15)],
                      ["2", "A", T(9), T(10)], ["2", "B", T(11), T(12)]]))
    r = process_mining.analyse(d, c)
    e = {(x["source"], x["target"]): x["frequency"] for x in r["edges"]}
    assert e == {("A", "B"): 3, ("B", "A"): 1}
    assert r["complexity"]["variants"] == 2 and r["summary"]["rework_case_rate_pct"] == 50
    assert r["cyclic_groups"] == [["A", "B"]]


def test_sla_compliance():
    d, c = mined(log([["1", "A", T(9), T(10)], ["2", "A", T(9), T(15)]], sla_hours=[2, 2]))
    assert process_mining.analyse(d, c)["summary"]["sla"]["compliance_pct"] == 50


def test_filters_keep_whole_cases():
    d, _ = mined(log([["1", "A", T(9), T(10)], ["1", "B", T(10), T(11)], ["2", "A", T(9, day=5), T(10, day=5)]], department=["X", "Y", "X"]))
    f = process_mining.apply_filters
    assert len(f(d, {"department": "Y"})) == 2
    assert f(d, {"date_from": "2024-03-04"})["case_id"].unique().tolist() == ["2"]
    assert f(d, {"date_to": "2024-03-01"})["case_id"].unique().tolist() == ["1"]
    assert len(f(d, {"variant": "A → B"})) == 2


# ---------------------------------------------------------------- bottlenecks
def test_bottleneck_score_is_transparent(bank):
    d, c = mined(bank)
    r = bottlenecks.analyse(d, c)
    for b in r["items"]:
        assert b["score"] == pytest.approx(sum(x["contribution"] for x in b["components"]))
        assert 0 <= b["score"] <= 100 and sum(x["weight"] for x in b["components"]) == pytest.approx(1)
    only_wait = bottlenecks.analyse(d, c, {k: float(k == "median_wait_h") for k in bottlenecks.DEFAULT_WEIGHTS})
    best = max(only_wait["items"], key=lambda b: b["median_wait_h"])
    assert only_wait["items"][0]["activity"] == best["activity"] and best["score"] == pytest.approx(100)


def test_bottleneck_missing_metrics_reweighted_and_bad_weights():
    d, c = mined(log([["1", "A", T(9), T(10)], ["1", "B", T(12), T(13)]]))
    r = bottlenecks.analyse(d, c)
    assert set(r["unavailable_metrics"]) == {"utilisation", "sla_violation_rate"}
    assert all(b["severity"] == "insufficient data" for b in r["items"])
    with pytest.raises(ValueError):
        bottlenecks.analyse(d, c, {"median_wait_h": -1})


# ---------------------------------------------------------------- costs
def test_costs_do_not_double_count():
    p = log([["1", "A", T(9), T(11)], ["1", "B", T(12), T(13)]], processing_cost=[50, None], hourly_resource_cost=[20, 30])
    assert cost_engine.event_cost(p.df).tolist() == [50, 30]


def test_costs_unavailable_and_waiting_not_costed():
    d, c = mined(log([["1", "A", T(9), T(11)]]))
    assert cost_engine.analyse(d, c, {"available": False})["available"] is False
    d, c = mined(log([["1", "A", T(9), T(10)], ["1", "B", T(15), T(16)]], processing_cost=[10, 10]))
    r = cost_engine.analyse(d, c, {"available": False})
    assert r["total_cost"] == 20 and r["delay"]["delay_opportunity_cost"] is None
    assert cost_engine.analyse(d, c, {"available": False}, {"delay_cost_per_hour": 3})["delay"]["delay_opportunity_cost"] == 15


def test_breakdowns_reconcile(result):
    c = result["cost"]
    for part in ("by_activity", "by_department", "waterfall"):
        assert sum(x.get("cost", x.get("value")) for x in c[part]) == pytest.approx(c["total_cost"])


def test_investment_maths():
    b = cost_engine.business_case(100, 20, 50)
    assert (b["net_annual_benefit"], b["first_year_net_benefit"]) == (80, 30)
    assert b["roi_first_year_pct"] == pytest.approx(100 * 30 / 70) and b["payback_months"] == pytest.approx(7.5)
    assert cost_engine.roi_pct(10, 0) is None and cost_engine.payback_months(50, -1) is None and cost_engine.payback_months(0, 5) == 0
    with pytest.raises(ValueError):
        cost_engine.convert(10, None)
    assert cost_engine.convert(10, 83) == 830


# ---------------------------------------------------------------- machine learning
def test_anomalies_find_injected_and_reproduce(bank):
    d, _ = mined(bank)
    a, b = anomaly_detection.analyse(d), anomaly_detection.analyse(d)
    assert a["flagged_indices"] == b["flagged_indices"]
    gt = pd.read_csv("datasets/ground_truth/banking_loan_approval_anomalies.csv")
    keys = set(zip(gt.case_id, gt.activity, gt.start_timestamp))
    f = d.loc[a["flagged_indices"]]
    hits = sum(k in keys for k in zip(f.case_id, f.activity, f.start_timestamp.dt.strftime("%Y-%m-%d %H:%M:%S")))
    assert hits / len(gt) > 0.5  # random flagging would recover about 2%


def test_small_data_is_refused():
    d, _ = mined(log([["1", "A", T(9), T(10)]]))
    assert not anomaly_detection.analyse(d)["available"] and not prediction.analyse(d)["available"]


def test_no_target_leakage(bank):
    """Changing everything that happens AFTER a prefix must leave that prefix's features unchanged."""
    d, _ = mined(bank)
    case = d["case_id"].value_counts().index[0]
    one = d[d["case_id"] == case].copy()
    f1 = prediction.build_prefixes(one)
    cols = prediction.feature_columns(f1)
    assert not {"remaining_h", "breach", "case_end_h"} & set(cols)
    k = 3
    cutoff = f1["t_h"].iloc[k - 1]
    later = one["end_h"] > cutoff
    shift = pd.Timedelta(hours=500)
    one.loc[later, "end_timestamp"] += shift
    one.loc[later, "end_h"] += 500
    one.loc[later, "activity"] = "CHANGED"
    one.loc[later, "processing_cost"] = 1e6
    f2 = prediction.build_prefixes(one)
    pd.testing.assert_frame_equal(f1[cols].head(k), f2[cols].head(k))
    assert f1["remaining_h"].iloc[0] != f2["remaining_h"].iloc[0]


def test_split_is_chronological_and_grouped(bank):
    d, _ = mined(bank)
    tr, te, info = prediction.split(prediction.build_prefixes(d))
    assert not set(tr.case_id) & set(te.case_id)
    assert tr["case_end_h"].max() <= te["case_start_h"].min() and info["test_cases"] > 100


def test_metrics_are_consistent(result):
    p = result["prediction"]
    c = p["classification"]
    (tn, fp), (fn, tp) = c["confusion"]
    assert c["metrics"]["precision"] == pytest.approx(tp / (tp + fp)) and c["metrics"]["recall"] == pytest.approx(tp / (tp + fn))
    assert tn + fp + fn + tp == c["test_samples"]
    assert p["regression"]["metrics"]["mae"] < min(b["mae"] for b in p["regression"]["baselines"])


# ---------------------------------------------------------------- optimisation
def opt_input(**kw):
    return dict(departments=[dict(name="X", headcount=3, hourly_cost=10, min_staff=1, max_staff=5)],
                activities=[dict(name="A", demand_h=150)], eligibility=[dict(department="X", activity="A", efficiency=1, current_h=150)],
                hours_per_fte=100, span_days=365, target_utilisation=1.0, max_overtime_pct=0.0, **kw)


def test_optimum_by_hand():
    r = optimization.optimise(opt_input())
    assert r["status"] == "optimal" and r["proven_optimal"]
    assert r["solution"]["departments"][0]["optimised_headcount"] == 2  # 150 h needs 2 people at 100 h
    assert r["solution"]["cost"] == 2000 and r["solution"]["saving"] == 1000


def test_overtime_used_when_cheaper():
    i = opt_input()
    i["activities"][0]["demand_h"], i["max_overtime_pct"] = 105, 0.1
    s = optimization.optimise(i)["solution"]
    assert s["departments"][0]["optimised_headcount"] == 1 and s["cost"] == pytest.approx(1000 + 5 * 15)


@pytest.mark.parametrize("kw", [dict(budget=500), dict(demand_multiplier=10)])
def test_infeasible_never_returns_solution(kw):
    r = optimization.optimise(opt_input(**kw))
    assert r["status"] == "infeasible" and r["solution"] is None and not r["proven_optimal"]


def test_unbounded_reported():
    from scipy.optimize import Bounds, LinearConstraint
    r = optimization.solve_milp([-1.0], LinearConstraint([[1.0]], 0, np.inf), [0], Bounds(0, np.inf))
    assert r["x"] is None and r["status"] in ("unbounded", "solver_error") and not r["proven_optimal"]


def test_solution_satisfies_constraints(result):
    i = result["optimisation_inputs"]
    s = optimization.optimise(i)["solution"]
    for a in i["activities"]:
        assert sum(x["optimised_h"] for x in s["allocation"] if x["activity"] == a["name"]) >= a["demand_h"] - 1e-4
    for d in s["departments"]:
        assert d["assigned_h"] <= 0.85 * i["hours_per_fte"] * d["optimised_headcount"] + d["overtime_h"] + 1e-4


# ---------------------------------------------------------------- simulation
BASE = dict(annual_cost=1000.0, rework_share=0.2, labour_share=1.0)


def test_scenario_by_hand():
    r = simulation.evaluate(BASE, dict(automation_pct=10, rework_change_pct=-50))
    assert r["savings"] == pytest.approx(1000 - 1000 * 0.9 * 0.9)
    grown = simulation.evaluate(BASE, dict(volume_change_pct=50))
    assert grown["savings"] == 0  # growth alone is neither saving nor loss


def test_simulation_reproducible_and_ordered():
    a = simulation.simulate(BASE, dict(automation_pct=20, one_time_cost=100), n=2000, seed=7)
    assert a == simulation.simulate(BASE, dict(automation_pct=20, one_time_cost=100), n=2000, seed=7)
    assert a["monte_carlo"] != simulation.simulate(BASE, dict(automation_pct=20, one_time_cost=100), n=2000, seed=8)["monte_carlo"]
    n = {s["name"]: s["first_year_net"] for s in a["scenarios"]}
    assert n["Conservative"] < n["Expected"] < n["Optimistic"] and n["Baseline"] == 0
    m = a["monte_carlo"]
    assert m["p5"] < m["median"] < m["p95"] and 0 <= m["prob_positive"] <= 1 and sum(h["count"] for h in m["histogram"]) == 2000


@pytest.mark.parametrize("dist", ["triangular", "normal", "uniform", "lognormal", "fixed"])
def test_distributions(dist):
    x = simulation.draw(np.random.default_rng(1), dict(dist=dist, low=0.8, mode=1.0, high=1.25), 5000)
    assert (x >= 0).all() and np.median(x) == pytest.approx(1.0, abs=0.05)


@pytest.mark.parametrize("base,lev,kw", [(dict(annual_cost=0), {}, {}), (BASE, dict(automation_pct=150), {}), (BASE, {}, dict(n=10)),
                                         (BASE, {}, dict(uncertainty=dict(volume=dict(low=2, mode=1, high=3))))])
def test_simulation_rejects_bad_input(base, lev, kw):
    with pytest.raises(ValueError):
        simulation.simulate(base, lev, **kw)


# ---------------------------------------------------------------- recommendations
def test_recommendations_never_invent_costs(bank, result):
    recs = result["recommendations"]["items"]
    assert recs and all(r["business_case"] is None and r["implementation_cost"]["one_time"] is None for r in recs)
    first = next(r for r in recs if r["annual_savings"])
    again = pipeline.run(bank, dict(implementation_costs={first["id"]: dict(one_time=1000, recurring=100)}))
    r2 = next(r for r in again["recommendations"]["items"] if r["id"] == first["id"])
    assert r2["business_case"]["first_year_net_benefit"] == pytest.approx(first["annual_savings"] - 1100)
    assert result["recommendations"]["total_annual_savings"] < result["cost"]["annualised_total_cost"]


def test_assumption_bounds():
    with pytest.raises(ValueError):
        recommendations.merged({"realisation_pct": 140})


def test_json_safe():
    out = pipeline.clean({"a": float("nan"), "b": np.int64(3), "c": [math.inf]})
    assert out == {"a": None, "b": 3, "c": [None]}
