# Test report

Run on 15 December 2026, Windows 11, Python 3.12.10, Node.js 24.18. Figures were measured on this machine unless marked as live.

## Automated checks

| Check | Result |
|---|---|
| `pytest` (59 tests) | 59 passed |
| `ruff check` | passed |
| `eslint` | passed |
| `tsc --noEmit` | passed |
| `next build` | passed, 11 pages |
| `npm audit` | 0 known vulnerabilities |

The tests cover invalid files, missing values, duplicates, time zones, overlaps, graph building, filters, score arithmetic, cost reconciliation, ROI and payback edge cases, anomaly recall, target leakage, split integrity, solver constraints, infeasible and unbounded problems, simulation reproducibility, report contents, formula injection and API errors. Several expected values were worked out by hand.

## Manual checks on the production build (local)

| Check | Result |
|---|---|
| All pages viewed in a browser | Passed |
| Width 375 px | No horizontal overflow on any page; only the overview was inspected visually |
| Upload with renamed columns and 4 bad rows | 4 rows excluded, each explained |
| Filter leaving 147 cases | Models declined to train, with a reason |
| Budget too low in the optimiser | "Infeasible", no allocation shown |
| PDF and Excel download | Both produced |
| Workbook recalculated in Microsoft Excel 16 | 0 formula errors on 11 sheets; totals match the app and PDF |

## Model results on the synthetic data

Tested on later cases than those used for training.

| Dataset | MAE | Best baseline MAE | R² | Precision | Recall | F1 | ROC-AUC | Injected anomalies found |
|---|---|---|---|---|---|---|---|---|
| Banking | 22.0 h | 28.7 h | 0.49 | 0.80 | 0.47 | 0.59 | 0.81 | 111 of 156 (255 flags) |
| Manufacturing | 9.5 h | 16.9 h | 0.71 | 0.36 | 0.65 | 0.46 | 0.89 | 91 of 135 (232 flags) |
| Procurement | 24.4 h | 27.8 h | 0.60 | 0.41 | 0.40 | 0.40 | 0.72 | 132 of 192 (266 flags) |
| Insurance | 20.4 h | 25.7 h | 0.40 | 0.51 | 0.46 | 0.49 | 0.80 | 91 of 124 (181 flags) |

The breach model is weak on procurement, and misses over half of all breaches in three of the four datasets. Roughly half of the anomaly flags were not injected. They include long queue waits and natural extremes.

## Benchmark (`backend/benchmark.py`)

| Rows | Analysis | JSON | Excel | PDF | Peak memory |
|---|---|---|---|---|---|
| 5,000 | 1.4 s | 0.26 MB | 1.2 s, 0.52 MB | 0.1 s | 229 MB |
| 13,000 | 3.2 s | 0.37 MB | 2.7 s, 1.31 MB | 0.1 s | 295 MB |
| 30,000 | 5.8 s | 0.38 MB | 5.8 s, 2.70 MB | 0.1 s | 426 MB |
| 60,000 | 6.8 s | 0.38 MB | 11.5 s, 5.08 MB | 0.1 s | 657 MB |

The 5.08 MB workbook exceeded Vercel's response limit, so the input-data sheet was capped at 40,000 rows afterwards.

## Live deployment

Tested at <https://optima-process-optimizer.vercel.app> on 15 December 2026. Times are single requests and include the network.

| Check | Result |
|---|---|
| First deployment | Failed: every API request returned 500, because Vercel read a `pyproject.toml` without dependencies instead of `requirements.txt`. Fixed by replacing that file with `ruff.toml` and `pytest.ini` |
| All 11 pages in a browser | Loaded with data, no console errors |
| First API request after deploying | 8.9 s |
| Analysis of the four demo datasets | 4.3 to 6.4 s; model errors match the local results |
| Optimiser, simulator | 0.4 s, 0.6 s |
| PDF, Excel (banking) | 5.7 s, 11.1 s |
| Upload of 24,000 rows, 3.75 MB | Analysis 11.2 s, Excel 20.7 s |
| Upload of 50,000 rows, 3.27 MB | Analysis 7.8 s, Excel 15.3 s |
| Upload of 4.45 MB | Rejected with a clear message |

## Not tested

- Memory use on Vercel, and cold starts beyond one observation.
- Clicking through uploads, scenarios and downloads in the browser on the live site. The same endpoints were tested there directly.
- Concurrent users and load.
- Browsers other than Chromium, and screen readers.
- Real company data.
