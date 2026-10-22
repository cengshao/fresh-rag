"""轻量压测：纯 httpx 并发，不依赖 hey/locust。

用法：
    python scripts/loadtest.py --base http://127.0.0.1:8000 \
        --endpoint /api/v1/public/schools --total 200 --concurrency 20

结果写入 results/loadtest-<endpoint>-<c>.json，含 P50/P95/P99、错误率、QPS。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import httpx

RESULTS = Path(__file__).resolve().parents[2] / "results"


async def _one(client: httpx.AsyncClient, url: str, headers: dict) -> tuple[int, float]:
    start = time.perf_counter()
    try:
        res = await client.get(url, headers=headers)
        return res.status_code, (time.perf_counter() - start) * 1000
    except Exception:  # noqa: BLE001 - 压测里失败也是数据
        return 0, (time.perf_counter() - start) * 1000


async def run(base: str, endpoint: str, total: int, concurrency: int, headers: dict) -> dict:
    url = f"{base}{endpoint}"
    latencies: list[float] = []
    errors = 0
    throttled = 0
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(timeout=30) as client:
        async def guarded() -> None:
            nonlocal errors, throttled
            async with sem:
                status, ms = await _one(client, url, headers)
                latencies.append(ms)
                # 429 是限流器主动拒绝，属于保护行为；要和真实 5xx 分开统计，
                # 否则压测结论会变成「系统扛不住」的误判。
                if status == 429:
                    throttled += 1
                elif status >= 400 or status == 0:
                    errors += 1

        started = time.perf_counter()
        await asyncio.gather(*[guarded() for _ in range(total)])
        elapsed = time.perf_counter() - started

    latencies.sort()

    def pct(p: float) -> float:
        if not latencies:
            return 0.0
        idx = min(len(latencies) - 1, int(len(latencies) * p))
        return round(latencies[idx], 1)

    data = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "endpoint": endpoint, "total": total, "concurrency": concurrency,
        "qps": round(total / elapsed, 1) if elapsed else 0,
        "p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99),
        "avg_ms": round(statistics.mean(latencies), 1) if latencies else 0,
        "error_rate": round(errors / max(total, 1) * 100, 2),
        "errors": errors,
        "throttled_rate": round(throttled / max(total, 1) * 100, 2),
        "throttled": throttled,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = endpoint.strip("/").replace("/", "-")
    (RESULTS / f"loadtest-{name}-c{concurrency}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--endpoint", default="/api/v1/public/schools")
    parser.add_argument("--total", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--token", default="", help="可选：管理员 token")
    parser.add_argument("--school", default="", help="可选：X-School-Id")
    args = parser.parse_args()

    headers: dict[str, str] = {}
    if args.token:
        headers["Authorization"] = f"Bearer {args.token}"
    if args.school:
        headers["X-School-Id"] = args.school

    data = asyncio.run(
        run(args.base, args.endpoint, args.total, args.concurrency, headers)
    )
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
