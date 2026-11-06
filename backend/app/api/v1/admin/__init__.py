"""管理端路由聚合。"""

from fastapi import APIRouter

from app.api.v1.admin import (
    appointments,
    assets,
    auth,
    checkin,
    dorm,
    flow,
    knowledge,
    map,
    messages,
    notice,
    payments,
    platform,
    recycle,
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
    auth, school, assets, schools, flow, map, knowledge, students, notice, users, system, checkin,
    appointments, dorm, messages, requests, reports, platform, recycle, payments,
):
    router.include_router(module.router)

__all__ = ["router"]
