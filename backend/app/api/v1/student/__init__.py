"""学生端路由聚合。"""

from fastapi import APIRouter

from app.api.v1.student import (
    appointments,
    auth,
    chat,
    checkin,
    dorm,
    flow,
    home,
    map,
    messages,
    notice,
    payment,
    profile,
    requests,
)

router = APIRouter()
for module in (
    auth, home, flow, map, chat, notice, profile, checkin, appointments, dorm, messages,
    requests, payment,
):
    router.include_router(module.router)

__all__ = ["router"]
