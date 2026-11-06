"""建校事务：学校 + 主校区 + 初始化配置 + 首任管理员。

单事务提交，任一步失败整体回滚，避免出现「半初始化的学校」无法清理。
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.security import hash_password
from app.db import templates as T
from app.models import Campus, Department, Faq, FlowTemplate, Major, Role, School, User
from app.schemas.flow import FlowNodeIn
from app.schemas.school import SchoolCreate
from app.services.audit import log_action
from app.services.clone import clone_school_config
from app.services.flow_service import replace_nodes

logger = get_logger(__name__)


async def _init_from_template(
    db: AsyncSession, school: School, campus: Campus, template_key: str = "comprehensive"
) -> dict[str, int]:
    stats = {"departments": 0, "majors": 0, "flow_templates": 1, "flow_nodes": 0, "faqs": 0}
    variant = T.get_variant(template_key)

    for idx, (name, code, majors) in enumerate(variant["departments"]):
        dept = Department(
            school_id=school.id, campus_id=campus.id, name=name, code=code,
            sort_order=idx, description="模板示例，可在组织架构中修改或删除",
        )
        db.add(dept)
        await db.flush()
        stats["departments"] += 1
        for m_idx, major_name in enumerate(majors):
            db.add(Major(
                department_id=dept.id, name=major_name,
                code=f"{code}{m_idx + 1:02d}", sort_order=m_idx,
            ))
            stats["majors"] += 1
    await db.flush()

    template = FlowTemplate(
        school_id=school.id, campus_id=campus.id, name="新生报到流程（模板）",
        code="freshman-default", version=1, status="draft", is_active=False,
        description="模板生成的 6 个标准环节，请按本校实际情况调整后发布启用。",
    )
    db.add(template)
    await db.flush()
    await replace_nodes(db, template, [
        FlowNodeIn(**node) for node in T.NEW_SCHOOL_NODES
    ])
    stats["flow_nodes"] = len(T.NEW_SCHOOL_NODES)

    for question, answer, category, keywords, is_hot in [*T.NEW_SCHOOL_FAQS, *variant["extra_faqs"]]:
        db.add(Faq(
            school_id=school.id, campus_id=campus.id, question=question, answer=answer,
            category=category, keywords=keywords, is_hot=is_hot,
        ))
        stats["faqs"] += 1
    await db.flush()
    return stats


async def create_school(
    db: AsyncSession,
    payload: SchoolCreate,
    *,
    operator: User,
) -> dict:
    code = payload.code.strip().upper()
    exists = (
        await db.execute(select(School).where(School.code == code))
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError(f"学校代码 {code} 已存在")

    if payload.init_mode == "clone":
        if payload.clone_from_school_id is None:
            raise ValidationError("克隆模式必须指定来源学校")
        source = (
            await db.execute(
                select(School).where(School.id == payload.clone_from_school_id)
            )
        ).scalar_one_or_none()
        if source is None:
            raise NotFoundError("来源学校不存在")

    school = School(
        name=payload.name.strip(),
        short_name=payload.short_name.strip(),
        code=code,
        logo_url=payload.logo_url,
        intro=payload.intro,
        address=payload.address,
        website=payload.website,
        phone=payload.phone,
        email=payload.email,
        theme_color=payload.theme_color,
        welcome_text=payload.welcome_text or f"欢迎你，{payload.name.strip()}新同学！",
        hotline=payload.hotline,
        report_start=payload.report_start,
        report_end=payload.report_end,
        contact_name=payload.contact_name,
        contact_phone=payload.contact_phone,
        status=payload.status,
        template_key=payload.template_key,
        initialized_at=date.today(),
    )
    db.add(school)
    await db.flush()

    campuses: list[Campus] = []
    for idx, item in enumerate(payload.campuses):
        bounds = (item.map_min_lng, item.map_min_lat, item.map_max_lng, item.map_max_lat)
        campus = Campus(
            school_id=school.id, name=item.name, code=item.code or f"C{idx + 1}",
            address=item.address, longitude=item.longitude, latitude=item.latitude,
            zoom=item.zoom, is_main=(idx == 0), sort_order=idx,
            map_provider=item.map_provider, map_key=item.map_key,
            base_map_image=item.base_map_image,
            map_min_lng=item.map_min_lng, map_min_lat=item.map_min_lat,
            map_max_lng=item.map_max_lng, map_max_lat=item.map_max_lat,
            # 建校时底图与四至一起给出，视为已校准
            map_calibrated_image=(
                item.base_map_image if item.base_map_image and all(v is not None for v in bounds) else ""
            ),
        )
        db.add(campus)
        campuses.append(campus)
    await db.flush()
    main = campuses[0]

    stats: dict[str, int] = {}
    if payload.init_mode == "template":
        stats = await _init_from_template(db, school, main, payload.template_key or "comprehensive")
    elif payload.init_mode == "clone":
        stats = await clone_school_config(
            db, source_school_id=payload.clone_from_school_id,  # type: ignore[arg-type]
            target_school_id=school.id, target_campus_id=main.id,
        )

    admin_info: dict[str, str] = {}
    if payload.admin is not None:
        taken = (
            await db.execute(select(User).where(User.username == payload.admin.username))
        ).scalar_one_or_none()
        if taken is not None:
            raise ConflictError(f"账号 {payload.admin.username} 已被占用，请更换用户名")
        # 必须限定 school_id 为空：角色支持校级自建后，同 code 会有多行，
        # 不加条件 scalar_one_or_none() 会抛 MultipleResultsFound，建校直接失败
        role = (
            await db.execute(
                select(Role).where(Role.code == "school_admin", Role.school_id.is_(None))
            )
        ).scalar_one_or_none()
        db.add(User(
            username=payload.admin.username,
            password_hash=hash_password(payload.admin.password),
            name=payload.admin.name or f"{school.short_name or school.name}管理员",
            phone=payload.admin.phone,
            school_id=school.id,
            role_id=role.id if role else None,
            campus_id=main.id,
            must_change_password=True,
        ))
        admin_info = {
            "username": payload.admin.username,
            "password": payload.admin.password,
        }

    await log_action(
        db, action="create_school", module="platform", target=school.name,
        detail={"code": code, "init_mode": payload.init_mode, **stats},
        user=operator, school_id=school.id, school_name=school.name,
    )
    await db.commit()

    logger.info("学校创建完成 name=%s mode=%s stats=%s", school.name, payload.init_mode, stats)
    return {
        "school_id": str(school.id),
        "school_code": code,
        "school_name": school.name,
        "campus_id": str(main.id),
        "init_mode": payload.init_mode,
        "stats": stats,
        "admin": admin_info,
    }


async def create_school_admin(
    db: AsyncSession,
    *,
    school: School,
    username: str,
    password: str,
    name: str = "",
    phone: str = "",
    operator: User,
) -> User:
    taken = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if taken is not None:
        raise ConflictError(f"账号 {username} 已被占用")
    role = (
        await db.execute(
            select(Role).where(Role.code == "school_admin", Role.school_id.is_(None))
        )
    ).scalar_one_or_none()
    main_campus = (
        await db.execute(
            select(Campus)
            .where(Campus.school_id == school.id)
            .order_by(Campus.sort_order)
            .limit(1)
        )
    ).scalars().first()
    user = User(
        username=username, password_hash=hash_password(password),
        name=name or f"{school.short_name or school.name}管理员", phone=phone,
        school_id=school.id, role_id=role.id if role else None,
        campus_id=main_campus.id if main_campus else None,
        must_change_password=True,
    )
    db.add(user)
    await log_action(
        db, action="create_school_admin", module="platform", target=username,
        detail={"school": school.name}, user=operator,
        school_id=school.id, school_name=school.name,
    )
    await db.commit()
    return user


async def clone_into_school(
    db: AsyncSession,
    *,
    target: School,
    source_school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    operator: User,
) -> dict[str, int]:
    if source_school_id == target.id:
        raise ValidationError("不能从自己克隆配置")
    source = (
        await db.execute(select(School).where(School.id == source_school_id))
    ).scalar_one_or_none()
    if source is None:
        raise NotFoundError("来源学校不存在")
    campus = (
        await db.execute(
            select(Campus).where(Campus.id == campus_id, Campus.school_id == target.id)
        )
    ).scalar_one_or_none()
    if campus is None:
        campus = (
            await db.execute(
                select(Campus).where(Campus.school_id == target.id).order_by(Campus.sort_order).limit(1)
            )
        ).scalars().first()
    if campus is None:
        raise ValidationError("目标学校还没有校区，请先创建校区")

    stats = await clone_school_config(
        db, source_school_id=source_school_id,
        target_school_id=target.id, target_campus_id=campus.id,
    )
    await log_action(
        db, action="clone_config", module="platform", target=target.name,
        detail={"from": source.name, **stats}, user=operator,
        school_id=target.id, school_name=target.name,
    )
    await db.commit()
    return stats
