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
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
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


class PasswordChangeRequiredError(AppError):
    """首次登录/被重置密码后，必须先改密才能访问业务接口。"""

    status_code = status.HTTP_403_FORBIDDEN
    code = "PASSWORD_CHANGE_REQUIRED"
    message = "请先修改初始密码后再继续操作"


class ConsentRequiredError(AppError):
    """个人信息处理告知未同意或版本已更新。"""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "CONSENT_REQUIRED"
    message = "请先阅读并同意《个人信息处理告知》"


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "") or "")


def _payload(code: str, message: str, detail: Any = None, request_id: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if detail is not None:
        body["detail"] = detail
    if request_id:
        body["request_id"] = request_id
    return body


def humanize_validation_error(err: dict[str, Any]) -> str:
    """把 Pydantic 的英文错误转成非技术用户能看懂的中文。

    只翻译常见类型；拿不到上下文时给通用提示，避免把英文堆到界面上。
    """
    kind = str(err.get("type") or "")
    ctx = err.get("ctx") or {}
    if kind == "missing":
        return "此项为必填"
    if kind == "string_too_short":
        return f"至少需要 {ctx.get('min_length', '')} 个字符"
    if kind == "string_too_long":
        return f"最多 {ctx.get('max_length', '')} 个字符"
    if kind == "string_pattern_mismatch":
        return "格式不正确，请检查填写内容"
    if kind == "value_error":
        raw = str(ctx.get("error") or "").strip()
        # 自定义校验器多数已经写中文；英文兜底不直接展示
        return raw if raw and any("\u4e00" <= ch <= "\u9fff" for ch in raw) else "填写内容不符合要求"
    if kind in ("greater_than", "greater_than_equal"):
        return f"需要不小于 {ctx.get('gt', ctx.get('ge', ''))}"
    if kind in ("less_than", "less_than_equal"):
        return f"需要不大于 {ctx.get('lt', ctx.get('le', ''))}"
    if kind in ("int_parsing", "float_parsing", "decimal_parsing"):
        return "请填写数字"
    if kind == "bool_parsing":
        return "请选择是或否"
    if kind in ("date_parsing", "datetime_parsing", "time_parsing"):
        return "日期或时间格式不正确"
    if kind == "url_parsing":
        return "请填写正确的网址"
    if kind == "uuid_parsing":
        return "编号格式不正确"
    if kind in ("enum", "literal_error"):
        return "选项不在允许范围内"
    if kind in ("list_type", "dict_type", "json_invalid"):
        return "数据格式不正确"
    if kind == "too_short":
        return "至少需要选择一项"
    return "填写内容不符合要求"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message, exc.detail, _request_id(request)),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [
            {
                "field": ".".join(str(p) for p in e.get("loc", [])[1:]),
                "msg": humanize_validation_error(e),
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_payload(
                "VALIDATION_ERROR",
                "有填写项不符合要求，请检查标红的地方",
                errors,
                _request_id(request),
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(f"HTTP_{exc.status_code}", str(exc.detail), None, _request_id(request)),
        )

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        logger.warning("数据库唯一约束冲突: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_payload(
                "CONFLICT",
                "保存失败：数据与已有记录重复，请检查名称、编号或账号是否已存在",
                None,
                _request_id(request),
            ),
        )

    @app.exception_handler(SQLAlchemyError)
    async def _db(request: Request, exc: SQLAlchemyError):
        from app.core.alerts import schedule_alert

        logger.exception("数据库异常")
        schedule_alert("数据库异常", str(exc)[:500], key="db_error")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload("DB_ERROR", "数据服务暂时不可用，请稍后重试", None, _request_id(request)),
        )

    @app.exception_handler(Exception)
    async def _unknown(request: Request, exc: Exception):
        from app.core.alerts import schedule_alert

        logger.exception("未捕获异常")
        schedule_alert("未捕获异常", f"{type(exc).__name__}: {exc}"[:500], key="unhandled")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload("INTERNAL_ERROR", "服务内部错误，请稍后重试", None, _request_id(request)),
        )
