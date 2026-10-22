"""轻量运行时指标：请求耗时、慢请求、错误率。

不引入 Prometheus 客户端依赖，用进程内计数器 + 固定分位桶，
够回答上线前最关心的三个问题：
1. 现在 P95 是多少？
2. 哪些接口在变慢？
3. 错误率有没有抬头？

多进程部署时每个进程各自统计，/metrics 需按实例抓取（或在网关侧聚合）。
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import APIRouter, Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging import get_logger

logger = get_logger(__name__)

SLOW_MS = 800          # 超过这个耗时记一条慢请求日志
WINDOW = 2000          # 每个路由保留最近 N 次采样
BUCKETS = (10, 25, 50, 100, 200, 400, 800, 1500, 3000)


class _Registry:
    def __init__(self) -> None:
        self._lock = Lock()
        self._latencies: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=WINDOW))
        self._status: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self._started = time.time()

    def record(self, route: str, status: int, elapsed_ms: float) -> None:
        with self._lock:
            self._latencies[route].append(elapsed_ms)
            self._status[route][str(status)] += 1

    def snapshot(self) -> dict:
        with self._lock:
            routes: dict[str, dict] = {}
            for route, samples in self._latencies.items():
                data = sorted(samples)
                n = len(data)
                if not n:
                    continue
                routes[route] = {
                    "count": n,
                    "p50": round(data[int(n * 0.50) - 1 if n > 1 else 0], 1),
                    "p95": round(data[min(n - 1, int(n * 0.95))], 1),
                    "p99": round(data[min(n - 1, int(n * 0.99))], 1),
                    "max": round(data[-1], 1),
                    "status": dict(self._status.get(route, {})),
                }
            return {"uptime_seconds": int(time.time() - self._started), "routes": routes}


REGISTRY = _Registry()


class MetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # 探针与静态资源不统计，避免污染分位
        path = request.url.path
        if path.startswith(("/healthz", "/readyz", "/metrics", "/uploads")):
            return await call_next(request)

        start = time.perf_counter()
        try:
            response = await call_next(request)
            status = response.status_code
        except Exception:
            status = 500
            raise
        finally:
            elapsed = (time.perf_counter() - start) * 1000
            # 用路由模板而不是真实路径，避免 /students/{uuid} 打散成上千条
            route = request.scope.get("route")
            label = getattr(route, "path", path) if route else path
            REGISTRY.record(label, status, elapsed)
            if elapsed >= SLOW_MS:
                logger.warning(
                    "慢请求 method=%s path=%s status=%s cost=%.0fms",
                    request.method, label, status, elapsed,
                )
        return response


router = APIRouter(tags=["运维"])


@router.get("/metrics", summary="运行时指标（进程内）")
async def metrics() -> dict:
    """给巡检脚本 / 轻量看板用；需要聚合时由网关逐实例抓取后相加。"""
    data = REGISTRY.snapshot()
    total = sum(r["count"] for r in data["routes"].values())
    errors = sum(
        n for r in data["routes"].values() for code, n in r["status"].items() if code.startswith("5")
    )
    data["total_requests"] = total
    data["server_errors"] = errors
    data["error_rate"] = round(errors / total * 100, 2) if total else 0.0
    return data
