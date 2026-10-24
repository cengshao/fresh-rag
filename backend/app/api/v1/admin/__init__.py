"""管理端路由聚合。"""

from fastapi import APIRouter

from app.api.v1.admin import (
    appointments,
    auth,
    checkin,
    dorm,
    flow,
    knowledge,
    map,
    messages,
    notice,
    platform,
    reports,
    requests,
    school,
    schools,
    students,
    system,
    users,
)

router = APIRouter()
for module in (
    auth, school, schools, flow, map, knowledge, students, notice, users, system, checkin,
    appointments, dorm, messages, requests, reports, platform,
):
    router.include_router(module.router)

__all__ = ["router"]
