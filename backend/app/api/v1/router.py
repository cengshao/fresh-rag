"""API v1 路由总装配。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import files, payment, public
from app.api.v1.admin import router as admin_router
from app.api.v1.student import router as student_router

api_router = APIRouter()
api_router.include_router(public.router)
api_router.include_router(files.router)
# 支付回调无鉴权，必须挂在学生端/管理端之外
api_router.include_router(payment.router)
api_router.include_router(admin_router, prefix="/admin")
api_router.include_router(student_router, prefix="/student")
