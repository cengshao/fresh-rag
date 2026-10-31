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
        route = request.scope.get("route")
        # 用路由模板而不是真实路径，避免 /students/{uuid} 打散成上千条
        label = getattr(route, "path", path) if route else path
        try:
            response = await call_next(request)
        except Exception:
            elapsed = (time.perf_counter() - start) * 1000
            REGISTRY.record(label, 500, elapsed)
            if elapsed >= SLOW_MS:
                logger.warning(
                    "慢请求 method=%s path=%s status=500 cost=%.0fms",
                    request.method, label, elapsed,
                )
            raise
        elapsed = (time.perf_counter() - start) * 1000
        REGISTRY.record(label, response.status_code, elapsed)
        if elapsed >= SLOW_MS:
            logger.warning(
                "慢请求 method=%s path=%s status=%s cost=%.0fms",
                request.method, label, response.status_code, elapsed,
            )
        return response


router = APIRouter(tags=["运维"])


@router.get("/metrics", summary="运行时指标（Prometheus 文本）")
async def metrics(request: Request):
    """给巡检脚本 / Prometheus 用；多进程按实例抓取后聚合。"""
    from fastapi import HTTPException

    from app.core.config import settings

    if settings.METRICS_TOKEN and request.headers.get("X-Metrics-Token") != settings.METRICS_TOKEN:
        raise HTTPException(status_code=404, detail="Not Found")
    data = REGISTRY.snapshot()
    lines = [
        "# HELP fresh_uptime_seconds 进程运行时长",
        "# TYPE fresh_uptime_seconds gauge",
        f"fresh_uptime_seconds {data['uptime_seconds']}",
        "# HELP fresh_route_latency_ms 路由耗时分位（窗口内）",
        "# TYPE fresh_route_latency_ms gauge",
        "# HELP fresh_route_requests_total 窗口内请求数",
        "# TYPE fresh_route_requests_total gauge",
    ]
    for route, item in data["routes"].items():
        label = route.replace('"', "")
        for quantile in ("p50", "p95", "p99", "max"):
            lines.append(
                f'fresh_route_latency_ms{{route="{label}",quantile="{quantile}"}} {item[quantile]}'
            )
        lines.append(f'fresh_route_requests_total{{route="{label}"}} {item["count"]}')
        for code, count in item["status"].items():
            lines.append(
                f'fresh_route_responses_total{{route="{label}",status="{code}"}} {count}'
            )
    from starlette.responses import PlainTextResponse

    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
