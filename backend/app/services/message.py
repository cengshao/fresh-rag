"""站内消息：群发、拉取、已读与自动提醒。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import (
    Message,
    MessageRead,
    Student,
    StudentFlowProgress,
)


def _now() -> datetime:
    return datetime.now(UTC)


REMIND_TITLE = "你的报到流程还没开始"
REMIND_BODY = "登录后可在线完成信息确认、材料上传与缴费，现场只需核验身份。"
# 单批写入条数与单轮下发上限：避免单校十万级名单把 worker 一轮拖到分钟级
REMIND_BATCH = 500
REMIND_LIMIT = 20000


async def send(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    title: str,
    body: str = "",
    audience: str = "all",
    department_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    category: str = "notice",
    link_type: str = "",
    link_id: str = "",
    sender_name: str = "学校",
    is_auto: bool = False,
    expires_at: datetime | None = None,
) -> Message:
    msg = Message(
        school_id=school_id, audience=audience, department_id=department_id,
        student_id=student_id, category=category, title=title[:120], body=body,
        link_type=link_type, link_id=link_id, sender_name=sender_name,
        is_auto=is_auto, expires_at=expires_at,
    )
    db.add(msg)
    await db.flush()
    return msg


def _audience_cond(student: Student):
    """一条 SQL 覆盖「全校 / 本院系 / 本人」三种受众。"""
    return or_(
        Message.audience == "all",
        and_(Message.audience == "dept", Message.department_id == student.department_id),
        and_(Message.audience == "student", Message.student_id == student.id),
    )


async def list_for_student(
    db: AsyncSession, student: Student, *, category: str = "", page: int = 1, size: int = 20
) -> dict:
    base = select(Message).where(
        Message.school_id == student.school_id, _audience_cond(student)
    )
    if category:
        base = base.where(Message.category == category)

    total = int(
        (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    )
    rows = (
        await db.execute(
            base.order_by(Message.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars().all()

    read_ids = set(
        (
            await db.execute(
                select(MessageRead.message_id).where(MessageRead.student_id == student.id)
            )
        ).scalars().all()
    )
    return {
        "total": total,
        "unread": sum(1 for m in rows if m.id not in read_ids),
        "items": [
            {
                "id": str(m.id),
                "category": m.category,
                "title": m.title,
                "body": m.body,
                "link_type": m.link_type,
                "link_id": m.link_id,
                "sender_name": m.sender_name,
                "is_read": m.id in read_ids,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ],
    }


async def unread_count(db: AsyncSession, student: Student) -> int:
    total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Message)
                .where(Message.school_id == student.school_id, _audience_cond(student))
            )
        ).scalar_one()
    )
    read = int(
        (
            await db.execute(
                select(func.count())
                .select_from(MessageRead)
                .where(MessageRead.student_id == student.id)
            )
        ).scalar_one()
    )
    return max(0, total - read)


async def mark_read(db: AsyncSession, student: Student, message_id: uuid.UUID) -> dict:
    msg = await db.get(Message, message_id)
    if msg is None or msg.school_id != student.school_id:
        raise NotFoundError("消息不存在")
    exists = (
        await db.execute(
            select(MessageRead).where(
                MessageRead.message_id == message_id, MessageRead.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if exists is None:
        db.add(MessageRead(message_id=message_id, student_id=student.id, read_at=_now()))
        await db.flush()
    return {"id": str(message_id), "is_read": True}


async def push_reminder(db: AsyncSession, school_id: uuid.UUID) -> int:
    """给「还没开始办理」的新生推一条待办提醒，同一天不重复。

    筛选全部下推到 SQL（相关子查询判断是否已有进度），写入按 500 一批 executemany。
    原先的做法是先全量捞出在校生、在 Python 里做集合差、再逐生 ``send()`` + ``flush()``，
    单校四千人就是四千次数据库往返 + 一份全量名单驻留内存。
    """
    today_start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    dup = (
        await db.execute(
            select(Message.id)
            .where(
                Message.school_id == school_id,
                Message.is_auto.is_(True),
                Message.category == "todo",
                Message.created_at >= today_start,
            )
            .limit(1)
        )
    ).first()
    if dup is not None:
        return 0

    # 有任何一条「已提交/已核验/已完成」的进度即视为已开始办理
    started = (
        select(StudentFlowProgress.id)
        .where(
            StudentFlowProgress.student_id == Student.id,
            StudentFlowProgress.status.in_(("submitted", "verified", "completed")),
        )
        .exists()
    )
    targets = list(
        (
            await db.execute(
                select(Student.id)
                .where(
                    Student.school_id == school_id,
                    Student.checkin_status == "not_started",
                    Student.is_active.is_(True),
                    # 软删除的新生不应再收到提醒
                    Student.deleted_at.is_(None),
                    ~started,
                )
                .limit(REMIND_LIMIT)
            )
        ).scalars().all()
    )
    if not targets:
        return 0

    now = _now()
    for start in range(0, len(targets), REMIND_BATCH):
        chunk = targets[start : start + REMIND_BATCH]
        await db.execute(
            insert(Message),
            [
                {
                    "id": uuid.uuid4(),
                    "school_id": school_id,
                    "audience": "student",
                    "department_id": None,
                    "student_id": sid,
                    "category": "todo",
                    "title": REMIND_TITLE,
                    "body": REMIND_BODY,
                    "link_type": "flow",
                    "link_id": "",
                    "is_auto": True,
                    "sender_name": "迎新助手",
                    "expires_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
                for sid in chunk
            ],
        )
    return len(targets)
