"""OPTIMA HTTP API. Stateless: uploads live in memory for one request and are never written to disk."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from analytics import ingestion, optimization, pipeline, reporting, simulation

DATA = Path(__file__).resolve().parent / "datasets"
MANIFEST = {m["id"]: m for m in json.loads((DATA / "manifest.json").read_text())}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MEDIA = {"csv": "text/csv; charset=utf-8", "xlsx": XLSX, "pdf": "application/pdf"}
log = logging.getLogger("optima")
app = FastAPI(title="OPTIMA Analytics API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)


@app.exception_handler(ValueError)
async def bad_input(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.exception_handler(Exception)
async def unexpected(_: Request, exc: Exception):
    log.error("Unhandled %s", type(exc).__name__)  # type only: messages can contain business data
    return JSONResponse({"detail": "The analysis failed unexpectedly. Check the column mapping or try a smaller file."}, status_code=500)


@app.middleware("http")
async def guard(request: Request, call_next):
    size = request.headers.get("content-length", "0")
    if size.isdigit() and int(size) > ingestion.MAX_UPLOAD_BYTES + 200_000:
        return JSONResponse({"detail": "The upload exceeds the 4 MB limit of the hosted version."}, status_code=413)
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def attachment(content: bytes, name: str, ext: str, cache: bool = False) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{name}.{ext}"'}
    if cache:
        headers["Cache-Control"] = "public, max-age=3600"
    return Response(content, media_type=MEDIA[ext], headers=headers)


def parse_config(config: str) -> dict:
    try:
        cfg = json.loads(config or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "config is not valid JSON.") from exc
    if not isinstance(cfg, dict):
        raise HTTPException(422, "config must be a JSON object.")
    return cfg


def load(file: UploadFile | None, dataset: str | None, cfg: dict):
    if file is not None:
        content = file.file.read(ingestion.MAX_UPLOAD_BYTES + 1)
        name = ingestion.sanitize_text(file.filename) or "upload"
        prepared, _ = ingestion.load_dataframe(content, name, cfg.get("mapping"))
        return prepared, dict(type="upload", name=name, synthetic=False)
    if dataset not in MANIFEST:
        raise HTTPException(404, "Choose a demonstration dataset or upload a file.")
    prepared, _ = ingestion.load_dataframe((DATA / MANIFEST[dataset]["csv"]).read_bytes(), f"{dataset}.csv")
    return prepared, dict(type="demo", id=dataset, name=MANIFEST[dataset]["label"], synthetic=True)


@app.get("/api/health")
def health():
    return dict(status="ok", version=app.version)


@app.get("/api/datasets")
def datasets():
    return list(MANIFEST.values())


@app.get("/api/datasets/{name}.{ext}")
def dataset_file(name: str, ext: str):
    if name not in MANIFEST or ext not in ("csv", "xlsx"):
        raise HTTPException(404, "Unknown dataset.")
    return attachment((DATA / f"{name}.{ext}").read_bytes(), f"SYNTHETIC_{name}", ext, cache=True)


@app.get("/api/template.{ext}")
def template(ext: str):
    if ext == "csv":
        return attachment(ingestion.template_csv().encode(), "optima_template", "csv", cache=True)
    if ext == "xlsx":
        return attachment(ingestion.template_xlsx(), "optima_template", "xlsx", cache=True)
    raise HTTPException(404, "Use csv or xlsx.")


@app.post("/api/inspect")
def inspect(file: UploadFile = File(...)):
    raw = ingestion.read_upload(file.file.read(ingestion.MAX_UPLOAD_BYTES + 1), file.filename or "")
    preview = [[ingestion.sanitize_text(v) for v in row] for row in raw.head(5).to_numpy().tolist()]
    return dict(columns=list(raw.columns), rows=len(raw), suggested_mapping=ingestion.suggest_mapping(list(raw.columns)), preview=preview,
                required=ingestion.REQUIRED, optional=ingestion.OPTIONAL, descriptions=ingestion.DATA_DICTIONARY)


@app.post("/api/analyze")
def analyze(file: UploadFile | None = File(None), dataset: str | None = Form(None), config: str = Form("{}")):
    cfg = parse_config(config)
    prepared, source = load(file, dataset, cfg)
    return JSONResponse(pipeline.run(prepared, cfg, source))


class Department(BaseModel):
    name: str
    headcount: int = Field(ge=0, le=100_000)
    hourly_cost: float = Field(ge=0)
    min_staff: int = Field(0, ge=0)
    max_staff: int = Field(1000, ge=0)


class Activity(BaseModel):
    name: str
    demand_h: float = Field(ge=0)


class Pair(BaseModel):
    department: str
    activity: str
    efficiency: float = 1.0
    current_h: float = Field(0, ge=0)


class OptimizeRequest(BaseModel):
    departments: list[Department] = Field(min_length=1, max_length=60)
    activities: list[Activity] = Field(min_length=1, max_length=100)
    eligibility: list[Pair] = Field(min_length=1, max_length=optimization.MAX_PAIRS)
    hours_per_fte: float = Field(gt=0)
    span_days: float = Field(365, gt=0)
    target_utilisation: float = 0.85
    demand_multiplier: float = 1.0
    overtime_multiplier: float = 1.5
    max_overtime_pct: float = 0.1
    budget: float | None = Field(None, gt=0)


@app.post("/api/optimize")
def optimize(body: OptimizeRequest):
    return pipeline.clean(optimization.optimise(body.model_dump()))


class SimulateRequest(BaseModel):
    baseline: dict
    levers: dict[str, float] = {}
    uncertainty: dict[str, dict] = {}
    n: int = 5000
    seed: int = Field(42, ge=0, le=2**32 - 1)


@app.post("/api/simulate")
def simulate(body: SimulateRequest):
    return pipeline.clean(simulation.simulate(body.baseline, body.levers, body.uncertainty, body.n, body.seed))


@app.post("/api/report.{ext}")
def report(ext: str, file: UploadFile | None = File(None), dataset: str | None = Form(None), config: str = Form("{}")):
    """Re-runs the analysis (nothing is stored server-side) and renders it.

    config.optimisation and config.simulation may hold the last request bodies used in the UI.
    """
    if ext not in ("xlsx", "pdf"):
        raise HTTPException(404, "Use xlsx or pdf.")
    cfg = parse_config(config)
    prepared, source = load(file, dataset, cfg)
    result, frame = pipeline.run(prepared, cfg, source, with_frame=True)
    opt = None
    if result["optimisation_inputs"]["available"]:
        body = OptimizeRequest(**cfg["optimisation"]).model_dump() if cfg.get("optimisation") else result["optimisation_inputs"]
        opt = pipeline.clean(optimization.optimise(body))
    sim = None
    if cfg.get("simulation") and result["simulation_baseline"]["available"]:
        s = SimulateRequest(**{**cfg["simulation"], "baseline": result["simulation_baseline"]})
        sim = pipeline.clean(simulation.simulate(s.baseline, s.levers, s.uncertainty, s.n, s.seed))
    content = reporting.build_pdf(result, opt, sim) if ext == "pdf" else reporting.build_xlsx(result, frame, opt, sim)
    if os.environ.get("VERCEL") and len(content) > 4_400_000:
        raise HTTPException(422, "The report is too large for the hosted version. Apply a filter, or run OPTIMA locally.")
    return attachment(content, "optima_report", ext)
