"""站内消息：群发、拉取、已读与自动提醒。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import locks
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
# 催办任务的跨进程锁 key，worker 与手动催办共用
REMIND_LOCK_KEY = 510_731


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


def _visible(student: Student, now: datetime | None = None):
    """学生此刻「能看到的」消息：本校 + 受众命中 + 未过期。

    列表、未读数、标记已读三处必须走同一个条件。此前 unread_count 用
    「总数 - 已读记录数」相减，而已读记录不校验可见性（过期消息、换院系后
    不再命中受众的消息都还留着已读记录），未读数会被压小甚至夹成 0。
    """
    moment = now or _now()
    return and_(
        Message.school_id == student.school_id,
        _audience_cond(student),
        or_(Message.expires_at.is_(None), Message.expires_at > moment),
    )


def _unread_exists(student: Student):
    """该生是否已读这条消息（相关子查询，配合 `~` 使用）。"""
    return (
        select(MessageRead.id)
        .where(
            MessageRead.message_id == Message.id,
            MessageRead.student_id == student.id,
        )
        .exists()
    )


async def list_for_student(
    db: AsyncSession, student: Student, *, category: str = "", page: int = 1, size: int = 20
) -> dict:
    base = select(Message).where(_visible(student))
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

    # 只查当页的已读状态：原先捞全表已读记录，学生读得越多这里越慢
    page_ids = [m.id for m in rows]
    read_ids: set[uuid.UUID] = set()
    if page_ids:
        read_ids = set(
            (
                await db.execute(
                    select(MessageRead.message_id).where(
                        MessageRead.student_id == student.id,
                        MessageRead.message_id.in_(page_ids),
                    )
                )
            ).scalars().all()
        )
    return {
        # 角标口径必须与 /messages/unread 一致，不能用「当前页未读数」
        "unread": await unread_count(db, student),
        "total": total,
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


async def unread_count(
    db: AsyncSession, student: Student, *, category: str = ""
) -> int:
    """当前对所有学生可见、且该生尚未读过的消息条数。"""
    stmt = select(func.count()).select_from(Message).where(
        _visible(student), ~_unread_exists(student)
    )
    if category:
        stmt = stmt.where(Message.category == category)
    return int((await db.execute(stmt)).scalar_one())


async def mark_read(db: AsyncSession, student: Student, message_id: uuid.UUID) -> dict:
    """标记已读。只允许操作「当前可见」的消息，重复调用幂等。"""
    visible = (
        await db.execute(
            select(Message.id).where(Message.id == message_id, _visible(student))
        )
    ).scalar_one_or_none()
    # 不可见与不存在返回同一个 404，避免用状态码探测别校/别院系消息
    if visible is None:
        raise NotFoundError("消息不存在")

    try:
        # SAVEPOINT：并发两次点击时靠 uq_message_read 兜住，不污染外层事务
        async with db.begin_nested():
            db.add(MessageRead(message_id=message_id, student_id=student.id, read_at=_now()))
            await db.flush()
    except IntegrityError:
        pass
    return {"id": str(message_id), "is_read": True}


async def push_reminder(db: AsyncSession, school_id: uuid.UUID) -> int:
    """给「还没开始办理」的新生推一条待办提醒，同一天不重复。

    worker 定时任务与管理员手动催办可能同时触发，先去重之外的 dup 检查本身
    不是原子的，这里用跨进程锁把整轮下发串起来，抢不到锁直接跳过本轮。
    """
    if not await locks.try_lock(db, REMIND_LOCK_KEY):
        return 0
    try:
        return await _push_reminder_locked(db, school_id)
    finally:
        await locks.unlock(db, REMIND_LOCK_KEY)


async def _push_reminder_locked(db: AsyncSession, school_id: uuid.UUID) -> int:
    """筛选全部下推到 SQL（相关子查询判断是否已有进度），写入按 500 一批 executemany。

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
