"""Model B: remaining-time regression and SLA-breach classification on case prefixes.

A sample is the state of a case right after its k-th event completes. Every feature uses only events that
have COMPLETED by that moment. Split is chronological and grouped by case: training cases must have ended
before the cut-off, test cases start after it; straddling cases are dropped.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, precision_score, r2_score, recall_score, roc_auc_score

from .cost_engine import event_cost

MIN_CASES, MIN_TEST_CASES, MAX_TRAIN = 200, 40, 15_000
CATEGORICAL = ["last_activity", "last_department", "priority", "customer_segment"]


def build_prefixes(d: pd.DataFrame) -> pd.DataFrame:
    """Prefix samples ordered by event completion."""
    x = d.assign(_cost=event_cost(d)).sort_values(["case_id", "end_h", "start_h"], kind="mergesort").reset_index(drop=True)
    g = x.groupby("case_id", sort=False)
    case_start, case_end = g["start_h"].transform("min"), g["end_h"].transform("max")
    f = pd.DataFrame({"case_id": x["case_id"], "t_h": x["end_h"], "case_start_h": case_start, "case_end_h": case_end})
    f["events_completed"] = g.cumcount() + 1
    f["elapsed_h"] = x["end_h"] - case_start
    f["last_duration_h"] = x["duration_h"]
    f["processing_so_far_h"] = g["duration_h"].cumsum()
    f["repeats_so_far"] = (x.groupby(["case_id", "activity"]).cumcount() > 0).groupby(x["case_id"], sort=False).cumsum()
    f["last_activity"] = x["activity"]
    if x["_cost"].notna().mean() > 0.8:
        f["cost_so_far"] = x["_cost"].fillna(0).groupby(x["case_id"], sort=False).cumsum()
    if "department" in x:
        f["last_department"] = x["department"]
    for c in ("priority", "customer_segment", "sla_hours", "transaction_value"):
        if c in x:
            f[c] = g[c].transform("first")  # case attributes known at registration
    if "sla_hours" in f:
        f["sla_hours"] = f["sla_hours"].astype(float)
        f["sla_budget_left_h"] = f["sla_hours"] - f["elapsed_h"]
    when = x["end_timestamp"]
    f["hour"], f["weekday"], f["month"] = when.dt.hour, when.dt.day_of_week, when.dt.month
    # Open cases at time t: started by t and not yet finished at t. Observable at t.
    cs = np.sort(g["start_h"].min().to_numpy())
    ce = np.sort(g["end_h"].max().to_numpy())
    f["open_cases"] = np.searchsorted(cs, f["t_h"], side="right") - np.searchsorted(ce, f["t_h"], side="right")
    f["remaining_h"] = f["case_end_h"] - f["t_h"]
    if "sla_hours" in f:
        f["breach"] = np.where(f["sla_hours"].notna(), (f["case_end_h"] - f["case_start_h"]) > f["sla_hours"], np.nan)
    return f


NON_FEATURES = {"case_id", "t_h", "case_start_h", "case_end_h", "remaining_h", "breach"}


def feature_columns(f: pd.DataFrame) -> list[str]:
    return [c for c in f.columns if c not in NON_FEATURES]


def split(f: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    cases = f.groupby("case_id").agg(s=("case_start_h", "first"), e=("case_end_h", "first"))
    cut = float(cases["s"].quantile(0.7))
    tr, te = cases.index[cases["e"] <= cut], cases.index[cases["s"] > cut]
    info = dict(train_cases=int(len(tr)), test_cases=int(len(te)), dropped_straddling_cases=int(len(cases) - len(tr) - len(te)),
                cutoff=pd.Timestamp(cut * 3600, unit="s", tz="UTC").isoformat(), method="chronological, grouped by case")
    return f[f["case_id"].isin(tr)], f[f["case_id"].isin(te)], info


def encode(train: pd.DataFrame, test: pd.DataFrame, cols: list[str]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """One-hot (levels learned on train only) plus train-median imputation for numeric columns."""
    tr, te, names = [], [], []
    for c in cols:
        if c in CATEGORICAL:
            for lv in train[c].dropna().value_counts().head(25).index:
                tr.append((train[c] == lv).to_numpy(float))
                te.append((test[c] == lv).to_numpy(float))
                names.append(f"{c}={lv}")
        else:
            m = train[c].median()
            m = 0.0 if pd.isna(m) else m
            tr.append(train[c].fillna(m).to_numpy(float))
            te.append(test[c].fillna(m).to_numpy(float))
            names.append(c)
    return np.column_stack(tr), np.column_stack(te), names


def _importance(model, names: list[str]) -> list[dict]:
    agg: dict[str, float] = {}
    for n, v in zip(names, model.feature_importances_):
        agg[n.split("=")[0]] = agg.get(n.split("=")[0], 0) + float(v)
    return [dict(feature=k, importance=v) for k, v in sorted(agg.items(), key=lambda t: -t[1])]


def _reg_metrics(y, p) -> dict:
    return dict(mae=float(mean_absolute_error(y, p)), rmse=float(np.sqrt(mean_squared_error(y, p))), r2=float(r2_score(y, p)))


def _class_confidence(auc: float | None, f1: float) -> str:
    if auc is None or auc < 0.65:
        return "low"
    return "good" if auc >= 0.8 and f1 >= 0.6 else "moderate"


def analyse(d: pd.DataFrame, seed: int = 42) -> dict:
    n_cases = d["case_id"].nunique()
    if n_cases < MIN_CASES:
        return dict(available=False, reason=f"At least {MIN_CASES} cases are needed for a credible out-of-time test; this "
                                            f"selection has {n_cases}. No model was trained.")
    f = build_prefixes(d)
    f = f[f["remaining_h"] > 0]  # completed cases have nothing to predict
    train, test, info = split(f)
    if info["test_cases"] < MIN_TEST_CASES or info["train_cases"] < MIN_CASES // 2 or not len(train) or not len(test):
        return dict(available=False, split=info, reason="The chronological split leaves too few train or test cases. "
                                                        "No model was trained.")
    if len(train) > MAX_TRAIN:
        train = train.sample(MAX_TRAIN, random_state=seed)
    cols = feature_columns(f)
    xtr, xte, names = encode(train, test, cols)
    ytr, yte = train["remaining_h"].to_numpy(), test["remaining_h"].to_numpy()
    reg = RandomForestRegressor(n_estimators=100, max_samples=0.6, min_samples_leaf=8, max_features=0.5, random_state=seed, n_jobs=1).fit(xtr, ytr)
    pred = reg.predict(xte)
    by_act = train.groupby("last_activity")["remaining_h"].mean()
    naive = np.full(len(yte), ytr.mean())
    lookup = test["last_activity"].map(by_act).fillna(ytr.mean()).to_numpy()
    m, b1, b2 = _reg_metrics(yte, pred), _reg_metrics(yte, naive), _reg_metrics(yte, lookup)
    lift = 100 * (1 - m["mae"] / b2["mae"]) if b2["mae"] > 0 else 0.0
    conf = "good" if lift >= 15 and m["r2"] >= 0.5 else "moderate" if lift >= 5 and m["r2"] >= 0.2 else "low"
    pick = np.random.default_rng(seed).choice(len(yte), min(400, len(yte)), replace=False)
    q10, q90 = np.quantile(yte - pred, [0.1, 0.9])
    regression = dict(model="Random Forest regressor", metrics=m, confidence=conf, mae_improvement_vs_best_baseline_pct=lift,
                      baselines=[dict(name="Training mean", **b1), dict(name="Mean by last activity", **b2)],
                      test_samples=int(len(yte)), importance=_importance(reg, names),
                      residual_interval_80=[float(q10), float(q90)],
                      actual_vs_predicted=[dict(actual=float(yte[i]), predicted=float(pred[i])) for i in pick])

    cls: dict = dict(available=False, reason="No sla_hours values were supplied.")
    if "breach" in f:
        tr, te = train[train["breach"].notna()], test[test["breach"].notna()]
        # Once the budget is gone the outcome is already known; scoring those rows would inflate the metrics.
        tr, te = tr[tr["sla_budget_left_h"] > 0], te[te["sla_budget_left_h"] > 0]
        yt, ye = tr["breach"].astype(int).to_numpy(), te["breach"].astype(int).to_numpy()
        pos_cases = tr.loc[tr["breach"] == 1, "case_id"].nunique()
        if len(yt) == 0 or len(ye) == 0 or pos_cases < 20 or len(np.unique(yt)) < 2:
            cls = dict(available=False, reason=f"Only {pos_cases} breaching training cases (20 needed). No classifier was trained.")
        else:
            xa, xb, nm = encode(tr, te, cols)
            clf = RandomForestClassifier(n_estimators=100, max_samples=0.6, min_samples_leaf=8, class_weight="balanced_subsample",
                                         random_state=seed, n_jobs=1).fit(xa, yt)
            prob = clf.predict_proba(xb)[:, 1]
            yp = (prob >= 0.5).astype(int)
            base = int(yt.mean() >= 0.5)
            auc = float(roc_auc_score(ye, prob)) if len(np.unique(ye)) == 2 else None
            cls = dict(available=True, model="Random Forest classifier", threshold=0.5, test_samples=int(len(ye)),
                       metrics=dict(precision=float(precision_score(ye, yp, zero_division=0)),
                                    recall=float(recall_score(ye, yp, zero_division=0)),
                                    f1=float(f1_score(ye, yp, zero_division=0)), roc_auc=auc,
                                    accuracy=float((ye == yp).mean())),
                       baseline=dict(name="Majority class", accuracy=float((ye == base).mean()),
                                     f1=float(f1_score(ye, np.full(len(ye), base), zero_division=0))),
                       test_breach_rate=float(ye.mean()), train_breach_rate=float(yt.mean()),
                       confusion=confusion_matrix(ye, yp, labels=[0, 1]).tolist(), importance=_importance(clf, nm),
                       confidence=_class_confidence(auc, float(f1_score(ye, yp, zero_division=0))),
                       note="Evaluated only on moments when the SLA had not yet been breached.")
    return dict(available=True, split=info, features=cols, regression=regression, classification=cls,
                limitations=["Metrics come from a single out-of-time hold-out, not from live operation.",
                             "Several samples come from one case, so they are correlated; effective sample size is the number of test cases.",
                             "Importance shows what the model uses, not what causes delay.",
                             "Performance degrades if the process, staffing or demand changes after the training period."])
