"""平台级接口：学校（租户）管理、建校、状态流转、克隆配置、平台总览。

全部端点要求平台超管身份（``is_superuser`` 且不隶属学校），学校管理员访问返回 403。
"""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.tenant import get_platform_admin
from app.db.session import get_db
from app.models import Campus, School, Student, User
from app.schemas.common import Message
from app.schemas.school import (
    CampusOut,
    PlatformStats,
    SchoolAdminIn,
    SchoolCreate,
    SchoolListItem,
    SchoolUpdate,
)
from app.services.audit import log_action
from app.services.provision import clone_into_school, create_school, create_school_admin
from app.services.school_import import import_packs
from app.services.school_pack import extract_pack_zip, load_all, resolve_pack_root
from app.services.school_stats import list_schools, platform_summary

router = APIRouter(prefix="/schools", tags=["平台-学校管理"])

VALID_STATUS = ("trial", "active", "suspended", "archived")


def _to_list_item(school: School, stats: dict) -> SchoolListItem:
    data = SchoolListItem.model_validate(school)
    data.campus_count = stats.get("campus_count", 0)
    data.student_count = stats.get("student_count", 0)
    data.department_count = stats.get("department_count", 0)
    data.document_count = stats.get("document_count", 0)
    data.flow_status = stats.get("flow_status", "none")
    data.last_active_at = school.updated_at.isoformat() if school.updated_at else ""
    return data


async def _load_school(db: AsyncSession, school_id: uuid.UUID) -> School:
    school = (await db.execute(select(School).where(School.id == school_id))).scalar_one_or_none()
    if school is None:
        raise NotFoundError("学校不存在")
    return school


@router.get("", response_model=list[SchoolListItem], summary="学校列表（含统计）")
async def read_schools(
    q: str | None = Query(None),
    status: str | None = Query(None),
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = await list_schools(db)
    items = []
    for school, stats in rows:
        if q and q.strip().lower() not in f"{school.name}{school.short_name}{school.code}".lower():
            continue
        if status and school.status != status:
            continue
        items.append(_to_list_item(school, stats))
    return items


@router.get("/platform/stats", response_model=PlatformStats, summary="平台总览统计")
async def read_platform_stats(
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    return PlatformStats(**await platform_summary(db))


@router.post("", summary="新建学校（模板/克隆/空白初始化）")
async def create_school_api(
    payload: SchoolCreate,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    return await create_school(db, payload, operator=operator)


@router.post("/import-pack", summary="导入学校数据包（zip）")
async def import_pack_api(
    file: UploadFile = File(...),
    dry_run: bool = Form(True),
    update: bool = Form(False),
    admin_password: str = Form(""),
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """上传数据包 zip：默认只校验（dry_run），确认后再执行导入。

    密码策略：数据包只声明管理员用户名，密码由本次请求传入；
    留空则随机生成，随响应返回一次，账号强制首登改密。
    """
    if Path(file.filename or "").suffix.lower() != ".zip":
        raise ValidationError("只支持 .zip 数据包")
    blob = await file.read()
    if not blob:
        raise ValidationError("上传内容为空")
    if len(blob) / 1024 / 1024 > settings.MAX_UPLOAD_MB:
        raise ValidationError(f"压缩包超过 {settings.MAX_UPLOAD_MB}MB 限制")
    if admin_password and len(admin_password) < 8:
        raise ValidationError("初始密码至少 8 位")

    with tempfile.TemporaryDirectory(prefix="school-pack-") as tmp:
        root = Path(tmp)
        try:
            written = extract_pack_zip(blob, root)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        packs = load_all(resolve_pack_root(root))
        if not packs:
            raise ValidationError("压缩包里没有找到学校数据包（缺少 meta.json）")

        results = await import_packs(
            db,
            packs,
            operator=operator,
            update=update,
            dry_run=dry_run,
            admin_password=admin_password or None,
        )

    # 审计由 import_pack 内部按校写入（带 school_id，学校管理员也能在自己的审计里看到），
    # 这里不再重复写一条平台级记录，避免出现界面查不到的孤儿审计。
    return {
        "dry_run": dry_run,
        "files": written,
        "packages": len(packs),
        "results": [item.model_dump(mode="json") for item in results],
    }


@router.get("/{school_id}", response_model=SchoolListItem, summary="学校详情")
async def read_school(
    school_id: uuid.UUID,
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await _load_school(db, school_id)
    rows = {s.id: st for s, st in await list_schools(db)}
    return _to_list_item(school, rows.get(school.id, {}))


@router.put("/{school_id}", response_model=SchoolListItem, summary="更新学校信息")
async def update_school_api(
    school_id: uuid.UUID,
    payload: SchoolUpdate,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await _load_school(db, school_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("status") and data["status"] not in VALID_STATUS:
        raise ValidationError("状态值非法")
    for k, v in data.items():
        setattr(school, k, v)
    await log_action(
        db, action="update_school", module="platform", target=school.name,
        detail={"fields": list(data.keys())}, user=operator, request=request,
        school_id=school.id, school_name=school.name,
    )
    await db.commit()
    await db.refresh(school)
    rows = {s.id: st for s, st in await list_schools(db)}
    return _to_list_item(school, rows.get(school.id, {}))


@router.post("/{school_id}/status", response_model=Message, summary="启用/停用/归档学校")
async def change_status(
    school_id: uuid.UUID,
    request: Request,
    status: str = Query(..., description="trial / active / suspended / archived"),
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    if status not in VALID_STATUS:
        raise ValidationError("状态值非法")
    school = await _load_school(db, school_id)
    if operator.school_id == school.id:
        raise ValidationError("不能修改自己所属学校的状态")
    school.status = status
    await log_action(
        db, action=f"school_{status}", module="platform", target=school.name,
        user=operator, request=request, school_id=school.id, school_name=school.name,
    )
    await db.commit()
    label = {"trial": "试用", "active": "启用", "suspended": "停用", "archived": "归档"}[status]
    return Message(message=f"{school.name} 已{label}")


@router.post("/{school_id}/clone-config", summary="从其他学校克隆配置")
async def clone_config_api(
    school_id: uuid.UUID,
    request: Request,
    source_school_id: uuid.UUID = Query(...),
    campus_id: uuid.UUID | None = Query(None),
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    target = await _load_school(db, school_id)
    stats = await clone_into_school(
        db, target=target, source_school_id=source_school_id,
        campus_id=campus_id, operator=operator,
    )
    return {"success": True, "stats": stats, "message": "配置克隆完成"}


@router.post("/{school_id}/admins", summary="为学校创建管理员账号")
async def create_admin_api(
    school_id: uuid.UUID,
    payload: SchoolAdminIn,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await _load_school(db, school_id)
    user = await create_school_admin(
        db, school=school, username=payload.username, password=payload.password,
        name=payload.name, phone=payload.phone, operator=operator,
    )
    return {
        "id": str(user.id), "username": user.username,
        "message": "管理员已创建，初始密码仅显示一次，请及时转交并提醒修改",
    }


@router.get("/{school_id}/admins", summary="学校管理员列表")
async def list_admins(
    school_id: uuid.UUID,
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(select(User).where(User.school_id == school_id).order_by(User.created_at))
    ).scalars().all()
    return [
        {
            "id": str(u.id), "username": u.username, "name": u.name, "phone": u.phone,
            "is_active": u.is_active,
            "role": u.role.name if u.role else "",
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else "",
        }
        for u in rows
    ]


@router.delete("/{school_id}", response_model=Message, summary="删除学校（无新生时才允许）")
async def delete_school_api(
    school_id: uuid.UUID,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await _load_school(db, school_id)
    student_count = int(
        (
            await db.execute(
                select(func.count()).select_from(Student).where(Student.school_id == school_id)
            )
        ).scalar_one()
    )
    if student_count:
        raise ValidationError(f"该学校还有 {student_count} 名新生，请先转出或删除后再操作")
    name = school.name
    await db.delete(school)
    await log_action(
        db, action="delete_school", module="platform", target=name,
        user=operator, request=request, school_id=school_id, school_name=name,
    )
    await db.commit()
    return Message(message=f"{name} 已删除")


@router.get("/{school_id}/campuses", response_model=list[CampusOut], summary="学校校区列表")
async def list_campuses(
    school_id: uuid.UUID,
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Campus).where(Campus.school_id == school_id).order_by(Campus.sort_order)
        )
    ).scalars().all()
    return list(rows)
