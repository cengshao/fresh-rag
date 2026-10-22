"""学生端首页数据。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Campus, Faq, Notice, School, Student
from app.schemas.student import HomeOverview
from app.services.flow_service import build_progress

router = APIRouter(prefix="/home", tags=["学生端-首页"])


@router.get("", response_model=HomeOverview, summary="报到首页聚合数据")
async def home(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
) -> HomeOverview:
    school = (
        await db.execute(select(School).where(School.id == student.school_id))
    ).scalar_one_or_none()
    campus = (
        await db.execute(
            select(Campus).where(
                Campus.id == student.campus_id, Campus.school_id == student.school_id
            )
        )
    ).scalar_one_or_none()
    progress = await build_progress(db, student)

    notice_stmt = select(Notice).where(
        Notice.school_id == student.school_id, Notice.status == "published"
    )
    notice_stmt = notice_stmt.where(
        or_(Notice.campus_id == student.campus_id, Notice.campus_id.is_(None))
    )
    notices = (
        await db.execute(
            notice_stmt.order_by(Notice.is_top.desc(), Notice.published_at.desc()).limit(6)
        )
    ).scalars().all()

    faqs = (
        await db.execute(
            select(Faq)
            .where(
                Faq.school_id == student.school_id,
                Faq.is_active.is_(True),
                Faq.is_hot.is_(True),
            )
            .order_by(Faq.sort_order)
            .limit(6)
        )
    ).scalars().all()

    todo_count = sum(
        1 for item in progress.items if item.can_submit and item.is_required
    )
    countdown = None
    if school and school.report_start:
        countdown = (school.report_start - date.today()).days

    # ---- 首页角标：与主数据同一次读取，只加 3 条 count ----
    from sqlalchemy import func

    from app.models import Material, StudentRequest
    from app.schemas.student import HomeBadges
    from app.services.message import unread_count

    pending_materials = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Material)
                .where(
                    Material.student_id == student.id,
                    Material.status == "pending",
                )
            )
        ).scalar_one()
    )
    pending_requests = int(
        (
            await db.execute(
                select(func.count())
                .select_from(StudentRequest)
                .where(
                    StudentRequest.student_id == student.id,
                    StudentRequest.status == "pending",
                )
            )
        ).scalar_one()
    )
    unread_messages = await unread_count(db, student)

    current = next((i for i in progress.items if i.can_submit and i.is_required), None)
    must_do: list[str] = []
    if current is not None:
        must_do.append("flow")
        if current.node_type == "material":
            must_do.append("material")
        elif current.node_type == "payment":
            must_do.append("payment")

    badges = HomeBadges(
        unread_messages=unread_messages,
        pending_materials=pending_materials,
        pending_requests=pending_requests,
        current_node_id=str(current.node_id) if current else None,
        current_node_name=current.name if current else "",
        must_do=must_do,
    )

    await db.commit()

    return HomeOverview(
        student={
            "id": str(student.id),
            "name": student.name,
            "student_no": student.student_no,
            "class_name": student.class_name,
            "department_name": student.department.name if student.department else "",
            "major_name": student.major.name if student.major else "",
            "dorm_name": student.dorm.name if student.dorm else "",
            "room_no": student.room_no,
            "bed_no": student.bed_no,
            "checkin_status": student.checkin_status,
            "must_change_password": student.must_change_password,
            "progress_percent": progress.percent,
        },
        school={
            "name": school.name if school else "",
            "short_name": school.short_name if school else "",
            "logo_url": school.logo_url if school else "",
            "cover_url": school.cover_url if school else "",
            "welcome_text": school.welcome_text if school else "",
            "theme_color": school.theme_color if school else "#1E5EFF",
            "report_start": school.report_start.isoformat() if school and school.report_start else "",
            "report_end": school.report_end.isoformat() if school and school.report_end else "",
            "hotline": (school.hotline or school.phone) if school else "",
            "service_hours": school.service_hours if school else "",
        },
        campus={
            "id": str(campus.id) if campus else "",
            "name": campus.name if campus else "",
            "address": campus.address if campus else "",
            "longitude": campus.longitude if campus else 0,
            "latitude": campus.latitude if campus else 0,
            "zoom": campus.zoom if campus else 16,
            "guide_text": campus.guide_text if campus else "",
        },
        progress=progress,
        notices=[
            {
                "id": str(n.id), "title": n.title, "summary": n.summary,
                "notice_type": n.notice_type, "is_top": n.is_top,
                "published_at": n.published_at.isoformat() if n.published_at else "",
            }
            for n in notices
        ],
        todo_count=todo_count,
        hot_faqs=[{"id": str(f.id), "question": f.question, "category": f.category} for f in faqs],
        countdown_days=countdown,
        guide_text=campus.guide_text if campus else "",
        badges=badges,
    )
