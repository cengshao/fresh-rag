"""平台运营接口：建校模板、用量、配置导入导出、平台公告（仅平台超管）。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.tenant import get_platform_admin
from app.db import templates as T
from app.db.session import get_db
from app.models import (
    Campus,
    ChatMessage,
    ChatSession,
    Department,
    Faq,
    KbChunk,
    KbDocument,
    Major,
    Notice,
    School,
    Student,
    User,
)
from app.services.audit import log_action

router = APIRouter(prefix="/platform", tags=["平台运营"])


@router.get("/school-templates", summary="可选建校模板")
async def school_templates(_: User = Depends(get_platform_admin)):
    return [
        {
            "key": v["key"],
            "name": v["name"],
            "description": v["description"],
            "departments": [d[0] for d in v["departments"]],
            "faq_count": len(T.NEW_SCHOOL_FAQS) + len(v["extra_faqs"]),
        }
        for v in T.TEMPLATE_VARIANTS.values()
    ]


@router.get("/schools/{school_id}/usage", summary="学校用量")
async def school_usage(
    school_id: uuid.UUID,
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await db.get(School, school_id)
    if school is None:
        raise NotFoundError("学校不存在")

    async def count(model, *cond) -> int:
        stmt = select(func.count()).select_from(model)
        for c in cond:
            stmt = stmt.where(c)
        return int((await db.execute(stmt)).scalar_one())

    queries = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ChatMessage)
                .join(ChatSession, ChatSession.id == ChatMessage.session_id)
                .where(ChatSession.school_id == school_id, ChatMessage.role == "user")
            )
        ).scalar_one()
    )

    return {
        "school_id": str(school_id),
        "school_name": school.name,
        "status": school.status,
        "students": await count(Student, Student.school_id == school_id),
        "campuses": await count(Campus, Campus.school_id == school_id),
        "departments": await count(Department, Department.school_id == school_id),
        "documents": await count(KbDocument, KbDocument.school_id == school_id),
        "chunks": await count(KbChunk, KbChunk.school_id == school_id),
        "chat_queries": queries,
        "quota_students": school.quota_students or 0,
        "expire_at": school.expire_at.isoformat() if school.expire_at else "",
    }


@router.get("/schools/{school_id}/export-config", summary="导出学校配置 JSON")
async def export_config(
    school_id: uuid.UUID,
    _: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    school = await db.get(School, school_id)
    if school is None:
        raise NotFoundError("学校不存在")

    campuses = (
        await db.execute(select(Campus).where(Campus.school_id == school_id))
    ).scalars().all()
    departments = (
        await db.execute(select(Department).where(Department.school_id == school_id))
    ).scalars().all()
    dept_ids = [d.id for d in departments]
    majors = (
        await db.execute(select(Major).where(Major.department_id.in_(dept_ids)))
    ).scalars().all() if dept_ids else []
    faqs = (
        await db.execute(select(Faq).where(Faq.school_id == school_id))
    ).scalars().all()

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "version": 1,
        "school": {
            "name": school.name, "short_name": school.short_name, "code": school.code,
            "theme_color": school.theme_color, "hotline": school.hotline,
            "welcome_text": school.welcome_text, "template_key": school.template_key,
        },
        "campuses": [
            {"name": c.name, "code": c.code, "address": c.address,
             "longitude": c.longitude, "latitude": c.latitude, "is_main": c.is_main}
            for c in campuses
        ],
        "departments": [
            {
                "name": d.name, "code": d.code, "contact": d.contact, "phone": d.phone,
                "location": d.location,
                "majors": [
                    {"name": m.name, "code": m.code, "level": m.level, "duration": m.duration}
                    for m in majors if m.department_id == d.id
                ],
            }
            for d in departments
        ],
        "faqs": [
            {"question": f.question, "answer": f.answer, "category": f.category,
             "keywords": f.keywords, "is_hot": f.is_hot}
            for f in faqs
        ],
    }


class ImportPayload(BaseModel):
    config: dict
    mode: str = Field(default="append", pattern="^(append|replace)$")


@router.post("/schools/{school_id}/import-config", summary="导入学校配置")
async def import_config(
    school_id: uuid.UUID,
    payload: ImportPayload,
    request: Request,
    user: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """导入导出的配置：仅补充院系/专业与 FAQ，不覆盖已有的流程与地图。"""
    school = await db.get(School, school_id)
    if school is None:
        raise NotFoundError("学校不存在")
    campus = (
        await db.execute(
            select(Campus).where(Campus.school_id == school_id, Campus.is_main.is_(True))
        )
    ).scalar_one_or_none() or (
        await db.execute(select(Campus).where(Campus.school_id == school_id))
    ).scalars().first()
    if campus is None:
        raise NotFoundError("该校尚未创建校区")

    created = {"departments": 0, "majors": 0, "faqs": 0}
    for item in payload.config.get("departments", []):
        exists = (
            await db.execute(
                select(Department).where(
                    Department.school_id == school_id, Department.code == item.get("code", "")
                )
            )
        ).scalar_one_or_none()
        if exists is not None:
            continue
        dept = Department(
            school_id=school_id, campus_id=campus.id, name=item["name"][:120],
            code=item.get("code", "")[:40], contact=item.get("contact", "")[:80],
            phone=item.get("phone", "")[:40], location=item.get("location", "")[:160],
        )
        db.add(dept)
        await db.flush()
        created["departments"] += 1
        for major in item.get("majors", []):
            db.add(Major(department_id=dept.id, name=major["name"][:120],
                         code=major.get("code", "")[:40]))
            created["majors"] += 1

    for item in payload.config.get("faqs", []):
        db.add(Faq(
            school_id=school_id, campus_id=campus.id,
            question=item["question"][:200], answer=item.get("answer", ""),
            category=item.get("category", "综合"), keywords=item.get("keywords", ""),
            is_hot=bool(item.get("is_hot")), is_active=True,
        ))
        created["faqs"] += 1

    await log_action(
        db, action="import_config", module="platform", target=str(school_id),
        detail=created, user=user, request=request, school_id=school_id,
    )
    await db.commit()
    return {"created": created}


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    content: str = ""
    summary: str = ""
    notice_type: str = Field(default="notice", pattern="^(notice|urgent|guide)$")


@router.post("/announcements", summary="向所有学校下发平台公告")
async def create_announcement(
    payload: AnnouncementIn,
    request: Request,
    user: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    notice = Notice(
        school_id=None, scope="platform", campus_id=None,
        title=payload.title, summary=payload.summary,
        content=payload.content, notice_type=payload.notice_type, status="published",
        is_top=True, published_at=datetime.now(UTC),
        author_name=user.name or "平台运营",
    )
    db.add(notice)
    await log_action(
        db, action="publish_platform_notice", module="platform",
        target=payload.title[:40], user=user, request=request,
    )
    await db.commit()
    return {"id": str(notice.id), "message": "平台公告已发布"}
