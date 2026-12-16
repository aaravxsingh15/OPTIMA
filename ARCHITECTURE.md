# Architecture

```
Browser (Next.js, React)
  |  holds the uploaded file and all settings in memory
  |  /api/*  same origin
  v
FastAPI (backend/main.py)  stateless, one request = one full analysis
  v
analytics/  ingestion -> process_mining -> bottlenecks -> cost_engine
            -> anomaly_detection -> prediction -> recommendations
            optimization, simulation   separate small JSON calls
            reporting                  XLSX and PDF
```

## Layout

```
OPTIMA/
  frontend/            Next.js app: app/ (11 pages), components/, hooks/, lib/, types/
  backend/
    main.py            HTTP layer, validation, limits
    analytics/         one module per engine, plus pipeline.py
    datasets/          generator, 4 CSV + 4 XLSX, manifest, ground_truth/
    tests/             pytest suite
    benchmark.py
  docs/                API and privacy notes
  vercel.json          two services, one domain
```

The original brief had `analytics/`, `api/`, `datasets/` and `tests/` at the top level. They sit under `backend/` because a Vercel service is built from a single root folder.

## Decisions

| Decision | Reason |
|---|---|
| Stateless API, file re-sent per request | Nothing has to be stored, so there is no retention to manage. Costs a little bandwidth. |
| One `/api/analyze` call for everything | Every page stays consistent with the same filters and weights. |
| Optimiser and simulator take JSON | They answer quickly and need no file. |
| React context, no state library | One analysis object and one configuration object are enough. |
| ReportLab vector charts | Avoids adding a plotting library to the function bundle. |
| scikit-learn 1.6.1 | The newest release was blocked by Windows Application Control on the development machine. |

## Serverless limits

| Limit (Vercel docs, checked December 2026) | Value | OPTIMA |
|---|---|---|
| Python bundle, unpacked | 500 MB | 310 MB, reported by the Vercel build |
| Request body | 4.5 MB | Uploads capped at 4 MB |
| Response body | 4.5 MB | Analysis about 0.4 MB; workbook row cap and size check |
| Duration (Hobby) | 300 s | Set to 120 s; 60,000 rows took 6.8 s to analyse locally |
| Memory (Hobby) | 2 GB | 657 MB peak at 60,000 rows |

## Errors

Bad input returns 4xx with a message that says what to fix. Unexpected failures return a generic 500; only the exception type is logged, because messages could contain business data.
