"""P95 latency of GET /api/daily (the audit's < 500ms target).

Runs the endpoint in-process against a real database, so no network or model
calls are involved:

    python scripts/bench-daily.py --db data/discovery.db --n 50

Exit code 1 when the P95 misses the target, so it can gate a release.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.api import create_app  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import init_database  # noqa: E402


def bench(db_url: str, runs: int, warmup: int) -> dict[str, float]:
    if db_url:
        os.environ["DB_URL"] = db_url
        get_settings.cache_clear()
    settings = get_settings()
    db = init_database(settings)
    client = TestClient(create_app(settings, database=db))
    for _ in range(warmup):
        client.get("/api/daily")
    timings: list[float] = []
    status = 0
    for _ in range(runs):
        started = time.perf_counter()
        response = client.get("/api/daily")
        timings.append((time.perf_counter() - started) * 1000)
        status = response.status_code
    timings.sort()
    index = max(0, int(round(0.95 * (len(timings) - 1))))
    return {
        "status": status,
        "runs": runs,
        "p50_ms": round(statistics.median(timings), 1),
        "p95_ms": round(timings[index], 1),
        "max_ms": round(timings[-1], 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="", help="DB_URL (default: from .env)")
    parser.add_argument("--n", type=int, default=50, help="timed requests (default 50)")
    parser.add_argument("--warmup", type=int, default=5, help="untimed warm-up requests")
    parser.add_argument("--target", type=float, default=500.0, help="P95 budget in ms (default 500)")
    args = parser.parse_args()
    result = bench(args.db or get_settings().db_url, args.n, args.warmup)
    print(
        f"status={result['status']} runs={result['runs']} "
        f"p50={result['p50_ms']}ms p95={result['p95_ms']}ms max={result['max_ms']}ms "
        f"target={args.target}ms"
    )
    if result["status"] != 200:
        print("endpoint did not return 200; nothing to measure")
        return 2
    return 0 if result["p95_ms"] <= args.target else 1


if __name__ == "__main__":
    raise SystemExit(main())
