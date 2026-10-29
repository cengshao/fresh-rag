"""请求级日志上下文：request_id 不依赖中间件参数传递。"""

from __future__ import annotations

from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
user_id_var: ContextVar[str] = ContextVar("user_id", default="")
school_id_var: ContextVar[str] = ContextVar("school_id", default="")


def set_request_context(request_id: str) -> None:
    request_id_var.set(request_id)


def set_actor_context(user_id: str = "", school_id: str = "") -> None:
    user_id_var.set(user_id)
    school_id_var.set(school_id)


def clear_request_context() -> None:
    request_id_var.set("")
    user_id_var.set("")
    school_id_var.set("")
