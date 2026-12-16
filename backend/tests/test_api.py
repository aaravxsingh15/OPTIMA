import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from main import app

client = TestClient(app, raise_server_exceptions=False)
SIM = dict(levers=dict(automation_pct=10, one_time_cost=1000), n=1000, seed=1)
MINI = ("case_id,activity,start_timestamp,end_timestamp\n1,=1+1,2024-01-01 09:00,2024-01-01 10:00\n"
        "1,<b>B</b> & co,2024-01-01 12:00,2024-01-01 13:00\n").encode()


def test_health_and_datasets():
    assert client.get("/api/health").json()["status"] == "ok"
    ds = client.get("/api/datasets").json()
    assert len(ds) == 4 and all(d["synthetic"] for d in ds)
    for d in ds:
        for ext in ("csv", "xlsx"):
            assert client.get(f"/api/datasets/{d['id']}.{ext}").status_code == 200
    assert client.get("/api/datasets/..%2Fsecret.csv").status_code == 404


def test_template_is_itself_valid():
    for ext in ("csv", "xlsx"):
        t = client.get(f"/api/template.{ext}").content
        r = client.post("/api/analyze", files={"file": (f"t.{ext}", t)})
        assert r.status_code == 200 and r.json()["quality"]["rows_valid"] == 2


@pytest.mark.parametrize("ds", ["banking_loan_approval", "manufacturing_production", "procurement_purchasing", "insurance_claim_processing"])
def test_analyze_every_dataset(ds):
    r = client.post("/api/analyze", data={"dataset": ds})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    b = r.json()
    assert b["source"]["synthetic"] and b["kpis"]["total_cost"] > 0 and b["prediction"]["available"]
    o = client.post("/api/optimize", json=b["optimisation_inputs"])
    assert o.status_code == 200 and o.json()["status"] == "optimal"
    assert client.post("/api/simulate", json=dict(baseline=b["simulation_baseline"], **SIM)).status_code == 200


def test_upload_minimal_log_degrades_gracefully():
    assert client.post("/api/inspect", files={"file": ("m.csv", MINI)}).json()["rows"] == 2
    r = client.post("/api/analyze", files={"file": ("m.csv", MINI)}).json()
    assert not r["source"]["synthetic"] and not r["cost"]["available"] and not r["prediction"]["available"]
    assert not r["optimisation_inputs"]["available"] and r["kpis"]["realizable_savings"] is None


def test_errors():
    assert client.post("/api/analyze").status_code == 404
    assert client.post("/api/analyze", data={"dataset": "banking_loan_approval", "config": "{bad"}).status_code == 422
    r = client.post("/api/analyze", files={"file": ("a.csv", b"foo,bar\n1,2\n")})
    assert r.status_code == 422 and "case_id" in r.json()["detail"]
    assert client.post("/api/analyze", data={"dataset": "banking_loan_approval", "config": json.dumps(dict(filters=dict(case_id="NOPE")))}).status_code == 422
    assert client.post("/api/inspect", files={"file": ("big.csv", b"x" * 4_500_000)}).status_code == 413
    assert client.post("/api/optimize", json={}).status_code == 422


def test_reports_demo():
    cfg = json.dumps(dict(simulation=SIM))
    x = client.post("/api/report.xlsx", data={"dataset": "insurance_claim_processing", "config": cfg})
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Executive Summary", "Validated Data", "Process Metrics", "Bottlenecks", "Anomalies", "Cost Breakdown", "Resource Optimisation",
                             "Scenarios", "Recommendations", "Assumptions & Methodology", "Data Dictionary"]
    assert "SYNTHETIC" in wb["Executive Summary"]["A2"].value and str(wb["Cost Breakdown"]["D5"].value).startswith("=")
    p = client.post("/api/report.pdf", data={"dataset": "insurance_claim_processing", "config": cfg})
    assert p.status_code == 200 and p.content[:5] == b"%PDF-" and len(p.content) > 10_000


def test_reports_hostile_minimal_upload():
    """Formula and markup in activity names must stay inert text."""
    x = client.post("/api/report.xlsx", files={"file": ("m.csv", MINI)})
    cells = [c.value for row in load_workbook(io.BytesIO(x.content))["Process Metrics"].iter_rows() for c in row]
    assert "'=1+1" in cells and "=1+1" not in cells
    assert client.post("/api/report.pdf", files={"file": ("m.csv", MINI)}).status_code == 200
