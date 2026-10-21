"""统一业务异常与错误码，前端按 code 做提示映射。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """业务异常基类。"""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "APP_ERROR"
    message: str = "请求处理失败"

    def __init__(self, message: str | None = None, *, detail: Any = None, code: str | None = None):
        self.message = message or self.message
        self.detail = detail
        if code:
            self.code = code
        super().__init__(self.message)


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"
    message = "资源不存在"


class ValidationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "VALIDATION_ERROR"
    message = "参数校验未通过"


class AuthError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "UNAUTHORIZED"
    message = "登录状态无效，请重新登录"


class PermissionError_(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "FORBIDDEN"
    message = "无权执行该操作"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"
    message = "数据冲突"


class RateLimitError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "RATE_LIMITED"
    message = "操作过于频繁，请稍后再试"


class SchoolRequiredError(AppError):
    """平台超管访问租户接口但未指定学校。"""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "SCHOOL_REQUIRED"
    message = "请先选择要管理的学校"


class SchoolSuspendedError(AppError):
    """学校已停用/归档，禁止访问。"""

    status_code = status.HTTP_403_FORBIDDEN
    code = "SCHOOL_SUSPENDED"
    message = "该学校已停用，请联系平台管理员"


class ConsentRequiredError(AppError):
    """个人信息处理告知未同意或版本已更新。"""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "CONSENT_REQUIRED"
    message = "请先阅读并同意《个人信息处理告知》"


def _payload(code: str, message: str, detail: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if detail is not None:
        body["detail"] = detail
    return body


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message, exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(p) for p in e.get("loc", [])[1:]), "msg": e.get("msg")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_payload("VALIDATION_ERROR", "参数校验未通过", errors),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(f"HTTP_{exc.status_code}", str(exc.detail)),
        )

    @app.exception_handler(IntegrityError)
    async def _integrity(_: Request, exc: IntegrityError):
        logger.warning("数据库唯一约束冲突: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_payload("CONFLICT", "数据已存在或违反唯一约束"),
        )

    @app.exception_handler(SQLAlchemyError)
    async def _db(_: Request, exc: SQLAlchemyError):
        logger.exception("数据库异常")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload("DB_ERROR", "数据服务暂时不可用"),
        )

    @app.exception_handler(Exception)
    async def _unknown(_: Request, exc: Exception):
        logger.exception("未捕获异常")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload("INTERNAL_ERROR", "服务内部错误，请稍后重试"),
        )
