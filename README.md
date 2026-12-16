# OPTIMA: Enterprise Process Optimizer

**Identify. Predict. Optimize.** Created by Aarav.

Live demo: <https://optima-process-optimizer.vercel.app>

OPTIMA turns a timestamped event log into a process map, a ranked list of bottlenecks, cost figures, delay predictions, a staffing plan and costed recommendations. Results can be exported as an Excel workbook with live formulas or a PDF report.

The included datasets are **synthetic**. This is an independent portfolio project and is not affiliated with any consulting firm.

## What it does

| Page | Content |
|---|---|
| Executive Overview | Eight defined KPIs and the main constraint |
| Data Workspace | CSV/XLSX upload, column mapping, data quality report, templates, demo datasets |
| Process Intelligence | Interactive process graph, variants, waiting heatmap, filters |
| Bottleneck Analysis | Transparent 0-100 score with editable weights |
| Predictive Analytics | Remaining time, SLA breach and anomaly models with baselines |
| Cost Intelligence | Direct cost, rework, cost of delay, unused capacity |
| Resource Optimisation | Mixed-integer staffing model with budget, overtime and cross-training |
| Scenario Simulator | Four scenarios, Monte Carlo, sensitivity |
| Recommendations | Rule-based actions; ROI and payback once you enter your costs |
| Reports, Settings | Excel and PDF export; currency, working hours, anomaly rate |

## Run locally

Needs Python 3.12 and Node.js 20.9 or later. Use two terminals.

```powershell
# Terminal 1: analytics API on http://127.0.0.1:8000
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --port 8000
```

```powershell
# Terminal 2: web app on http://localhost:3000
cd frontend
npm install
npm run dev
```

## Check

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m ruff check .
..\.venv\Scripts\python.exe datasets/generate_datasets.py   # rebuild the demo data
cd ..\frontend
npm run lint
npm run typecheck
npm run build
```

Measured results are in [TEST_REPORT.md](TEST_REPORT.md).

## Deploy to Vercel

`vercel.json` defines two [services](https://vercel.com/docs/services) in one project: Next.js serves the pages and FastAPI serves `/api/*` on the same domain. No environment variables, database or paid API are needed.

```powershell
npx vercel login
npx vercel --prod
```

Run both from this folder. Keep `backend/` free of a `pyproject.toml` without dependencies: Vercel then ignores `requirements.txt` and the API fails to start. Services are a Vercel beta feature. If they are unavailable to you, create two projects instead: one with root `backend`, one with root `frontend` and the environment variable `OPTIMA_API_URL` set to the first project's URL.

## API

Interactive documentation is served at `/api/docs`. See [docs/API.md](docs/API.md).

## Known limitations

- Hosted uploads are limited to 4 MB and 60,000 rows, because Vercel caps request bodies at 4.5 MB.
- The Excel export lists at most 40,000 input rows. Metrics always use every row.
- Cycle and waiting times are calendar hours. Working calendars are not modelled.
- Every case in the log is treated as complete, so unfinished cases understate cycle time.
- Models are retrained on each request and are not saved. Predictions are evaluated on past cases, not served for live ones.
- The first request after a quiet period is slower while the Python function starts.
- There is no sign-in or rate limiting. Add both before using real data in public.
- No security certification is held or claimed.

## Documentation

[Architecture](ARCHITECTURE.md), [Methodology](METHODOLOGY.md), [Data dictionary](DATA_DICTIONARY.md), [Test report](TEST_REPORT.md), [Privacy](docs/PRIVACY.md)
