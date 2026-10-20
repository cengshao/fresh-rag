"""管理端路由聚合。"""

from fastapi import APIRouter

from app.api.v1.admin import auth, flow, knowledge, map, notice, school, students, system, users

router = APIRouter()
for module in (auth, school, flow, map, knowledge, students, notice, users, system):
    router.include_router(module.router)

__all__ = ["router"]
