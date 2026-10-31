"""FastAPI 应用装配。"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.limiter import RateLimitMiddleware
from app.core.logging import get_logger, setup_logging
from app.core.metrics import MetricsMiddleware
from app.core.metrics import router as metrics_router

setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.db.init_db import init_db
    from app.db.session import check_db, engine

    logger.info("启动 %s v%s env=%s", settings.APP_NAME, settings.APP_VERSION, settings.ENV)
    await init_db()
    if not await check_db():
        logger.error("数据库连通性异常，接口可能不可用")
    yield
    await engine.dispose()
    logger.info("应用已关闭")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="面向高校迎新场景的配置化业务系统，内置 RAG 智能问答。",
    lifespan=lifespan,
    docs_url="/docs" if settings.DOCS_ENABLED else None,
    redoc_url="/redoc" if settings.DOCS_ENABLED else None,
    openapi_url="/openapi.json" if settings.DOCS_ENABLED else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-Id", "X-Process-Time"],
)
hosts = settings.trusted_host_list
if hosts and hosts != ["*"]:
    # 仅当显式配置了域名白名单时启用，避免本地 IP 访问被 Host 头拦截
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(MetricsMiddleware)

register_exception_handlers(app)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    """给每个请求分配可追踪编号，错误提示里回显，便于非技术用户报障。"""
    from app.core.log_context import clear_request_context, set_request_context

    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    set_request_context(request_id[:64])
    start = time.perf_counter()
    response = await call_next(request)
    cost = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time"] = f"{cost:.1f}"
    response.headers["X-Request-Id"] = request_id
    if response.status_code >= 500:
        logger.error(
            "请求失败 method=%s path=%s status=%s cost=%.0fms",
            request.method,
            request.url.path,
            response.status_code,
            cost,
        )
    clear_request_context()
    return response


# 上传目录不再静态暴露：所有文件必须经 /api/v1/files/* 网关鉴权后读取
settings.upload_path.mkdir(parents=True, exist_ok=True)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)
app.include_router(metrics_router)


@app.get("/healthz", tags=["运维"], summary="存活探针")
async def healthz() -> dict:
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}


@app.get("/readyz", tags=["运维"], summary="就绪探针")
async def readyz():
    from app.db.session import check_db

    db_ok = await check_db()
    redis_ok = True
    if settings.REDIS_REQUIRED:
        client = None
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
            await client.ping()
        except Exception:
            redis_ok = False
        finally:
            if client is not None:
                await client.aclose()
    ok = db_ok and redis_ok
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ready" if ok else "degraded",
            "database": db_ok,
            "redis": redis_ok,
        },
    )
