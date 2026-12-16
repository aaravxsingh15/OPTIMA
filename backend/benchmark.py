"""Benchmark the pipeline and reports on growing logs.  Usage: python benchmark.py"""
import json
import time

import pandas as pd

from analytics import ingestion, optimization, pipeline, reporting


def peak_mb() -> float:
    try:
        import psutil
        info = psutil.Process().memory_info()
        return getattr(info, "peak_wset", info.rss) / 1e6
    except ImportError:
        return float("nan")


if __name__ == "__main__":
    base = pd.read_csv("datasets/procurement_purchasing.csv")
    print(f"{'rows':>7} {'CSV MB':>7} {'analyse s':>10} {'JSON MB':>8} {'xlsx s':>7} {'xlsx MB':>8} {'pdf s':>6} {'peak MB':>8}")
    for target in (5_000, 13_000, 30_000, 60_000):
        parts = [base.assign(case_id=base["case_id"] + f"-{i}") for i in range(target // len(base) + 1)]
        csv = pd.concat(parts).head(target).to_csv(index=False).encode()
        t0 = time.perf_counter()
        p = ingestion.prepare(pd.read_csv(pd.io.common.BytesIO(csv), dtype=object), {c: c for c in base.columns})
        r, d = pipeline.run(p, {}, {"name": "benchmark", "synthetic": True}, with_frame=True)
        t1 = time.perf_counter()
        opt = pipeline.clean(optimization.optimise(r["optimisation_inputs"]))
        x = reporting.build_xlsx(r, d, opt, None)
        t2 = time.perf_counter()
        reporting.build_pdf(r, opt, None)
        t3 = time.perf_counter()
        print(f"{target:>7} {len(csv) / 1e6:>7.2f} {t1 - t0:>10.1f} {len(json.dumps(r)) / 1e6:>8.2f} {t2 - t1:>7.1f} {len(x) / 1e6:>8.2f} {t3 - t2:>6.1f} {peak_mb():>8.0f}")
