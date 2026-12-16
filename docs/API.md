# API

Base path `/api`. Interactive docs: `/api/docs`. Errors return `{"detail": "..."}`.

| Method and path | Input | Output |
|---|---|---|
| `GET /health` | | status |
| `GET /datasets` | | demo dataset list |
| `GET /datasets/{id}.{csv,xlsx}` | | file |
| `GET /template.{csv,xlsx}` | | upload template |
| `POST /inspect` | form: `file` | columns, preview, suggested mapping |
| `POST /analyze` | form: `file` or `dataset`, `config` (JSON text) | full analysis |
| `POST /optimize` | JSON: `optimisation_inputs` from the analysis, plus limits | solver result |
| `POST /simulate` | JSON: `baseline`, `levers`, `uncertainty`, `n`, `seed` | scenarios, Monte Carlo |
| `POST /report.{xlsx,pdf}` | same form as `/analyze` | file |

`config` keys, all optional: `mapping`, `filters` (`department`, `activity`, `priority`, `variant`, `case_id`, `date_from`, `date_to`), `weights`, `hours_per_day`, `contamination`, `currency`, `assumptions`, `cost_assumptions` (`delay_cost_per_hour`, `sla_penalty_per_breach`), `implementation_costs`. Reports also accept `optimisation` and `simulation`, the bodies last sent to those endpoints.

```bash
curl -F dataset=banking_loan_approval -F 'config={"currency":"INR"}' http://127.0.0.1:8000/api/analyze
```

Status codes: 404 unknown dataset, 413 file too large, 422 invalid input, 500 unexpected failure.
