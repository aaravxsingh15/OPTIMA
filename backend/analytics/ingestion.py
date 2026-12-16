"""Enterprise event-log ingestion, column mapping, validation and data-quality reporting.

Principles
  * Never fabricate business data: missing values stay missing and are reported.
  * Rows that cannot be analysed (missing/negative timestamps) are EXCLUDED and counted, never repaired.
  * Naive timestamps are interpreted as UTC (stated in the quality report); tz-aware are converted to UTC.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

MAX_UPLOAD_BYTES = 4 * 1024 * 1024  # Vercel serverless request body limit is 4.5 MB
MAX_ROWS = 60_000
MAX_TEXT_LEN = 120

REQUIRED = ["case_id", "activity", "start_timestamp", "end_timestamp"]
OPTIONAL = ["department", "employee_id", "resource_id", "processing_cost", "hourly_resource_cost", "priority",
            "status", "sla_hours", "transaction_value", "rework_flag", "customer_segment"]
NUMERIC = ["processing_cost", "hourly_resource_cost", "sla_hours", "transaction_value"]
TEXT = ["case_id", "activity", "department", "employee_id", "resource_id", "priority", "status", "customer_segment"]

SYNONYMS = {
    "case_id": ["case_id", "case", "caseid", "case id", "case_number", "case_no", "claim_no", "claim_id", "claim_number", "order_number", "order_no", "id", "order_id", "ticket_id", "trace"],
    "activity": ["activity", "task", "event", "step", "activity_name", "event_name", "operation"],
    "start_timestamp": ["start_timestamp", "start", "start_time", "started_at", "begin", "start_date", "timestamp"],
    "end_timestamp": ["end_timestamp", "end", "end_time", "completed_at", "complete", "finish", "end_date",
                      "complete_timestamp"],
    "department": ["department", "dept", "team", "unit", "function"],
    "employee_id": ["employee_id", "employee", "user", "agent", "worker", "assignee", "staff_id"],
    "resource_id": ["resource_id", "resource", "machine", "system", "equipment"],
    "processing_cost": ["processing_cost", "cost", "event_cost", "activity_cost", "direct_cost"],
    "hourly_resource_cost": ["hourly_resource_cost", "hourly_cost", "hourly_rate", "rate", "cost_per_hour"],
    "priority": ["priority", "urgency"],
    "status": ["status", "state", "outcome"],
    "sla_hours": ["sla_hours", "sla", "sla_h", "target_hours"],
    "transaction_value": ["transaction_value", "value", "amount", "order_value"],
    "rework_flag": ["rework_flag", "rework", "is_rework", "repeat"],
    "customer_segment": ["customer_segment", "segment", "customer_type"],
}

DATA_DICTIONARY = {
    "case_id": "Identifier of a process instance (required). Whitespace/case variants are normalised and reported.",
    "activity": "Name of the executed activity (required).",
    "start_timestamp": "When the activity started (required). Naive values are treated as UTC.",
    "end_timestamp": "When the activity ended (required). Must not precede the start.",
    "department": "Organisational unit performing the activity.",
    "employee_id": "Person performing the activity (used for headcount and utilisation).",
    "resource_id": "System/machine used (informational).",
    "processing_cost": "All-in direct cost of the event in the chosen currency (not added to hourly cost x duration).",
    "hourly_resource_cost": "Resource cost per hour; used for capacity and optimisation, and for cost when processing_cost is absent.",
    "priority": "Case priority label.",
    "status": "Case outcome/state label.",
    "sla_hours": "Maximum allowed case cycle time in hours (case-level; first value per case is used).",
    "transaction_value": "Business value of the case (informational).",
    "rework_flag": "True if the event is rework. If absent, rework is derived from repeated activities within a case.",
    "customer_segment": "Customer/product segment label.",
    "duration_h": "DERIVED: (end_timestamp - start_timestamp) in hours.",
}

_FORMULA_PREFIX = re.compile(r"^[=+\-@\t\r]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class IngestionError(ValueError):
    """User-facing validation failure."""


def sanitize_text(value) -> str | None:
    """Strip control chars, collapse whitespace, bound length. Formula neutralisation happens on export."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    s = _CTRL.sub("", str(value)).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:MAX_TEXT_LEN] if s else None


def neutralise_formula(value):
    """Prefix risky strings so spreadsheet apps never evaluate them (OWASP CSV-injection guidance)."""
    if isinstance(value, str) and _FORMULA_PREFIX.match(value):
        return "'" + value
    return value


def read_upload(content: bytes, filename: str) -> pd.DataFrame:
    if not content:
        raise IngestionError("The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise IngestionError(f"File is {len(content) / 1e6:.1f} MB; the limit is {MAX_UPLOAD_BYTES / 1e6:.0f} MB. "
                             "Filter or sample the log, or run the analytics API locally for larger files.")
    name = (filename or "").lower()
    try:
        if name.endswith(".xlsx"):
            if content[:2] != b"PK":
                raise IngestionError("File has an .xlsx extension but is not a valid XLSX container.")
            df = pd.read_excel(io.BytesIO(content), sheet_name=0, engine="openpyxl", dtype=object)
        elif name.endswith(".csv") or name.endswith(".txt"):
            text = None
            for enc in ("utf-8-sig", "latin-1"):
                try:
                    text = content.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            df = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=object)
        else:
            raise IngestionError("Unsupported file type. Upload a .csv or .xlsx file.")
    except IngestionError:
        raise
    except Exception as exc:  # noqa: BLE001 - convert parser failures to a friendly message
        raise IngestionError(f"Could not parse the file: {type(exc).__name__}: {str(exc)[:160]}") from exc
    df.columns = [str(c).strip() for c in df.columns]
    if len(df) == 0:
        raise IngestionError("The file contains a header but no data rows.")
    if len(df) > MAX_ROWS:
        raise IngestionError(f"File has {len(df):,} rows; the hosted limit is {MAX_ROWS:,}. "
                             "Filter the log or run the API locally.")
    return df


def suggest_mapping(columns: list[str]) -> dict[str, str | None]:
    norm = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in columns}
    used: set[str] = set()
    out: dict[str, str | None] = {}
    for field_name in REQUIRED + OPTIONAL:
        hit = None
        for syn in SYNONYMS[field_name]:
            key = re.sub(r"[^a-z0-9]", "", syn.lower())
            if key in norm and norm[key] not in used:
                hit = norm[key]
                break
        if hit:
            used.add(hit)
        out[field_name] = hit
    return out


@dataclass
class Prepared:
    df: pd.DataFrame
    quality: dict
    mapping: dict
    notes: list[str] = field(default_factory=list)


def _parse_ts(series: pd.Series) -> tuple[pd.Series, dict]:
    s = series.astype("object").where(series.notna(), None)
    raw_str = s.dropna().astype(str)
    has_tz = bool(raw_str.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})\s*$", regex=True).any()) if len(raw_str) else False
    parsed = pd.to_datetime(s, errors="coerce", utc=True, format="mixed")
    return parsed, {"timezone_aware_values_detected": has_tz}


def prepare(raw: pd.DataFrame, mapping: dict[str, str | None]) -> Prepared:
    """Apply mapping, validate, derive durations. Returns the analysable frame plus a data-quality report."""
    missing_req = [f for f in REQUIRED if not mapping.get(f) or mapping[f] not in raw.columns]
    if missing_req:
        raise IngestionError("Required fields are not mapped: " + ", ".join(missing_req))
    df = pd.DataFrame(index=raw.index)
    for f_name in REQUIRED + OPTIONAL:
        col = mapping.get(f_name)
        if col and col in raw.columns:
            df[f_name] = raw[col]
    n_raw = len(df)
    q: dict = {"rows_received": int(n_raw), "issues": [], "notes": []}

    for c in TEXT:
        if c in df:
            df[c] = df[c].map(sanitize_text)
    # inconsistent case ids: normalise whitespace/case variants
    raw_ids = df["case_id"].dropna()
    norm_ids = raw_ids.str.upper()
    variants = int(raw_ids.nunique() - norm_ids.nunique())
    if variants > 0:
        df["case_id"] = df["case_id"].str.upper()
        q["issues"].append(dict(code="case_id_variants", severity="warning", count=variants,
                                message=f"{variants} case IDs differed only by letter case/whitespace and were merged."))
    for c in NUMERIC:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "rework_flag" in df:
        truthy = {"true", "1", "yes", "y", "t", "x"}
        falsy = {"false", "0", "no", "n", "f", ""}
        s = df["rework_flag"].map(lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v).strip().lower())
        df["rework_flag"] = s.map(lambda v: True if v in truthy else (False if v in falsy else None))

    st, tz1 = _parse_ts(df["start_timestamp"])
    en, tz2 = _parse_ts(df["end_timestamp"])
    df["start_timestamp"], df["end_timestamp"] = st, en
    tz_aware = tz1["timezone_aware_values_detected"] or tz2["timezone_aware_values_detected"]
    q["timezone"] = ("Timestamps carrying offsets were converted to UTC; values without offset were interpreted as UTC."
                     if tz_aware else "No timezone offsets found; timestamps were interpreted as UTC.")

    # missing values per column (before exclusion)
    q["missing_values"] = {c: int(df[c].isna().sum()) for c in df.columns}
    q["missing_pct"] = {c: round(100 * float(df[c].isna().mean()), 2) for c in df.columns}

    # required-field exclusions
    bad_key = df["case_id"].isna() | df["activity"].isna()
    bad_ts = df["start_timestamp"].isna() | df["end_timestamp"].isna()
    if bad_key.any():
        q["issues"].append(dict(code="missing_keys", severity="error", count=int(bad_key.sum()),
                                message=f"{int(bad_key.sum())} rows lack case_id or activity and were excluded."))
    if (bad_ts & ~bad_key).any():
        n = int((bad_ts & ~bad_key).sum())
        q["issues"].append(dict(code="missing_timestamps", severity="error", count=n,
                                message=f"{n} rows have a missing or unparseable timestamp and were excluded (not imputed)."))
    df = df[~(bad_key | bad_ts)].copy()

    neg = df["end_timestamp"] < df["start_timestamp"]
    if neg.any():
        q["issues"].append(dict(code="negative_duration", severity="error", count=int(neg.sum()),
                                message=f"{int(neg.sum())} rows end before they start and were excluded (not swapped)."))
        df = df[~neg].copy()

    dup_cols = [c for c in ["case_id", "activity", "start_timestamp", "end_timestamp", "employee_id", "resource_id"] if c in df]
    dups = df.duplicated(subset=dup_cols, keep="first")
    q["duplicate_rows"] = int(dups.sum())
    if dups.any():
        q["issues"].append(dict(code="duplicates", severity="warning", count=int(dups.sum()),
                                message=f"{int(dups.sum())} exact duplicate events were removed (first occurrence kept)."))
        df = df[~dups].copy()

    if len(df) == 0:
        raise IngestionError("No valid rows remain after validation. " + "; ".join(i["message"] for i in q["issues"]))

    df["duration_h"] = (df["end_timestamp"] - df["start_timestamp"]).dt.total_seconds() / 3600.0
    df = df.sort_values(["case_id", "start_timestamp", "end_timestamp"], kind="mergesort").reset_index(drop=True)

    per_case = df.groupby("case_id").size()
    single = int((per_case == 1).sum())
    if single:
        q["issues"].append(dict(code="single_event_cases", severity="info", count=single,
                                message=f"{single} cases have a single event (no waiting/flow information)."))
    zero = int((df["duration_h"] == 0).sum())
    if zero:
        q["issues"].append(dict(code="zero_duration", severity="info", count=zero,
                                message=f"{zero} events have zero duration (kept)."))
    for c in NUMERIC:
        if c in df and (df[c] < 0).any():
            n = int((df[c] < 0).sum())
            q["issues"].append(dict(code=f"negative_{c}", severity="warning", count=n,
                                    message=f"{n} negative values in {c} (kept as supplied; review for credits/refunds)."))
    if "sla_hours" in df:
        incons = int((df.groupby("case_id")["sla_hours"].nunique() > 1).sum())
        if incons:
            q["issues"].append(dict(code="sla_inconsistent", severity="warning", count=incons,
                                    message=f"{incons} cases have differing sla_hours across events; the first value is used."))

    q["rows_valid"] = int(len(df))
    q["rows_excluded"] = int(n_raw - len(df))
    q["cases"] = int(df["case_id"].nunique())
    q["activities"] = int(df["activity"].nunique())
    q["date_range"] = [df["start_timestamp"].min().isoformat(), df["end_timestamp"].max().isoformat()]
    q["optional_fields_present"] = [c for c in OPTIONAL if c in df and df[c].notna().any()]
    q["optional_fields_absent"] = [c for c in OPTIONAL if c not in df or not df[c].notna().any()]
    cost_avail = "processing_cost" in df and df["processing_cost"].notna().any()
    rate_avail = "hourly_resource_cost" in df and df["hourly_resource_cost"].notna().any()
    q["cost_basis"] = ("processing_cost" if cost_avail else "hourly_resource_cost x duration" if rate_avail
                       else "unavailable")
    if q["cost_basis"] == "unavailable":
        q["notes"].append("No cost fields were supplied: cost analytics are unavailable (nothing was assumed).")
    score = 100.0 - min(40.0, 100 * q["rows_excluded"] / max(n_raw, 1) * 2)
    mean_miss_req = np.mean([q["missing_pct"].get(c, 0) for c in REQUIRED])
    score -= min(20.0, mean_miss_req * 2)
    score -= min(10.0, 100 * q["duplicate_rows"] / max(n_raw, 1))
    q["quality_score"] = round(max(score, 0.0), 1)
    q["quality_score_definition"] = ("100 minus penalties: excluded rows (x2, max 40), required-field missingness "
                                     "(x2, max 20), duplicates (max 10). A heuristic, not a certification.")
    return Prepared(df=df, quality=q, mapping=mapping)


def load_dataframe(content: bytes, filename: str, mapping: dict | None = None) -> tuple[Prepared, list[str]]:
    raw = read_upload(content, filename)
    suggested = suggest_mapping(list(raw.columns))
    mp = {**suggested, **{k: v for k, v in (mapping or {}).items() if v}}
    return prepare(raw, mp), list(raw.columns)


def template_csv() -> str:
    header = ",".join(REQUIRED + OPTIONAL)
    ex = ("CASE-0001,Application Received,2024-03-01 09:00:00,2024-03-01 09:20:00,Front Office,FO-01,SYS-1,12.50,30,"
          "Normal,Completed,120,5000,False,Retail")
    ex2 = ("CASE-0001,Document Verification,2024-03-01 11:00:00,2024-03-01 12:10:00,Operations,OP-02,SYS-2,34.00,29,"
           "Normal,Completed,120,5000,False,Retail")
    return "\n".join([header, ex, ex2]) + "\n"


def template_xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "event_log"
    lines = [ln.split(",") for ln in template_csv().strip().split("\n")]
    for r in lines:
        ws.append(r)
    dd = wb.create_sheet("data_dictionary")
    dd.append(["field", "required", "description"])
    for k, v in DATA_DICTIONARY.items():
        dd.append([k, "yes" if k in REQUIRED else "no", v])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
