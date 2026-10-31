"""文件访问网关：替代原先公开的 /uploads 静态目录。

访问材料的三种合法方式（满足其一即可）：
1. 短期签名 token（前端 <img>/<a> 无法带请求头时使用）；
2. 管理员令牌 + `student:read` 权限 + 同校（院系管理员限本院系）；
3. 学生令牌 + 材料属于本人。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AuthError, NotFoundError
from app.core.policies import USABLE_SCHOOL_STATUS
from app.core.security import decode_token, password_version
from app.core.token_store import is_revoked
from app.db.session import get_db
from app.models import Material, School, Student, User
from app.services.files import guess_media_type, resolve_upload_path, verify_token

router = APIRouter(prefix="/files", tags=["文件访问"])


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return ""


async def _authorize(request: Request, db: AsyncSession, material: Material) -> bool:
    token = _bearer(request)
    if not token:
        return False
    payload = decode_token(token, expect="access")
    if not payload:
        return False

    scope = payload.get("scope")
    subject = str(payload.get("sub") or "")

    if scope == "student":
        if subject != str(material.student_id):
            return False
        student = await db.get(Student, material.student_id)
        if student is None or not student.is_active:
            return False
        # 与 get_current_student 保持一致：改密/停用/登出后旧令牌不能继续读材料
        if payload.get("pv") != password_version(student.password_hash):
            return False
        if await is_revoked(payload.get("jti")):
            return False
        school = await db.get(School, student.school_id)
        return bool(school and school.status in USABLE_SCHOOL_STATUS)

    if scope != "admin":
        return False

    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        return False
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        return False
    if payload.get("pv") != password_version(user.password_hash):
        return False
    # 与 get_current_user 保持一致：登出后的令牌、未改密账号都不能读材料
    if await is_revoked(payload.get("jti")):
        return False
    if user.must_change_password and settings.ENFORCE_PASSWORD_CHANGE:
        return False
    if not user.is_superuser and "student:read" not in user.permission_codes:
        return False

    student = await db.get(Student, material.student_id)
    if student is None:
        return False
    if user.is_superuser:
        return True
    if user.school_id != student.school_id:
        return False
    # 院系管理员只能看本院系学生的材料
    return not (user.department_id and student.department_id != user.department_id)


@router.get("/material/{material_id}", summary="预览/下载材料")
async def get_material(
    material_id: uuid.UUID,
    request: Request,
    token: str | None = Query(None, description="服务端签发的短期签名"),
    db: AsyncSession = Depends(get_db),
):
    material = await db.get(Material, material_id)
    if material is None:
        raise NotFoundError("材料不存在")

    allowed = bool(token) and verify_token("material", str(material_id), token or "")
    if not allowed:
        allowed = await _authorize(request, db, material)
    if not allowed:
        raise AuthError("无权访问该文件，请重新登录后重试")

    path = resolve_upload_path(material.file_path)
    if path is None or not path.is_file():
        raise NotFoundError("文件已丢失，请联系管理员重新上传")

    # 以磁盘扩展名为准推导 MIME，历史数据里被写坏的 mime 不再直接回给浏览器
    media_type = guess_media_type(path, "application/octet-stream")
    inline = media_type == "application/pdf" or media_type.startswith("image/")
    return FileResponse(
        path,
        media_type=media_type,
        filename=material.file_name or path.name,
        content_disposition_type="inline" if inline else "attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )
