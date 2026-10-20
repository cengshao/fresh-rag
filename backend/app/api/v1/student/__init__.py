"""学生端路由聚合。"""

from fastapi import APIRouter

from app.api.v1.student import auth, chat, flow, home, map, notice, profile

router = APIRouter()
for module in (auth, home, flow, map, chat, notice, profile):
    router.include_router(module.router)

__all__ = ["router"]
