"""流程编排校验与新生进度推进。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.models import (
    CheckinPoint,
    FlowNode,
    FlowNodeDependency,
    FlowTemplate,
    Student,
    StudentFlowProgress,
)
from app.schemas.flow import FlowNodeIn, FlowValidationError, FlowValidationResult
from app.schemas.student import ProgressItem, ProgressOverview

logger = get_logger(__name__)

DONE_STATUSES = ("verified", "completed")


def _now() -> datetime:
    return datetime.now(UTC)


def validate_nodes(nodes: list[FlowNodeIn]) -> FlowValidationResult:
    """校验节点依赖：code 唯一、依赖存在、无自依赖、全图无环（Kahn 拓扑排序）。"""
    errors: list[FlowValidationError] = []
    codes = [n.code for n in nodes]
    duplicated = {c for c in codes if codes.count(c) > 1}
    if duplicated:
        errors.append(FlowValidationError(message=f"节点编码重复：{'、'.join(sorted(duplicated))}"))
    code_set = set(codes)
    graph: dict[str, list[str]] = {c: [] for c in codes}
    indegree = {c: 0 for c in codes}
    for node in nodes:
        for dep in node.depends_on:
            if dep == node.code:
                errors.append(FlowValidationError(node_code=node.code, message="节点不能依赖自身"))
                continue
            if dep not in code_set:
                errors.append(
                    FlowValidationError(node_code=node.code, message=f"依赖的前置节点不存在：{dep}")
                )
                continue
            graph[dep].append(node.code)
            indegree[node.code] += 1

    order: list[str] = []
    if not errors:
        queue = [c for c in codes if indegree[c] == 0]
        while queue:
            cur = queue.pop(0)
            order.append(cur)
            for nxt in graph[cur]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
        if len(order) != len(codes):
            cycle_nodes = [c for c in codes if c not in order]
            errors.append(
                FlowValidationError(message=f"节点依赖存在环路：{' → '.join(cycle_nodes)}")
            )
    return FlowValidationResult(valid=not errors, errors=errors, order=order)


async def replace_nodes(db: AsyncSession, template: FlowTemplate, nodes: list[FlowNodeIn]) -> None:
    result = validate_nodes(nodes)
    if not result.valid:
        raise ValidationError(
            "流程配置校验未通过",
            detail=[e.model_dump() for e in result.errors],
        )
    existing = (
        await db.execute(select(FlowNode).where(FlowNode.template_id == template.id))
    ).scalars().all()
    for node in existing:
        await db.delete(node)
    await db.flush()

    created: dict[str, FlowNode] = {}
    for item in sorted(nodes, key=lambda n: n.order_no):
        payload = item.model_dump(exclude={"depends_on"})
        node = FlowNode(template_id=template.id, **payload)
        db.add(node)
        created[item.code] = node
    await db.flush()

    for item in nodes:
        for dep in item.depends_on:
            db.add(
                FlowNodeDependency(
                    node_id=created[item.code].id, depends_on_node_id=created[dep].id
                )
            )
    await db.flush()


async def get_active_template(db: AsyncSession, campus_id: uuid.UUID) -> FlowTemplate | None:
    return (
        await db.execute(
            select(FlowTemplate)
            .where(FlowTemplate.campus_id == campus_id, FlowTemplate.is_active.is_(True))
            .order_by(FlowTemplate.published_at.desc().nullslast())
        )
    ).scalars().first()


async def resolve_template(db: AsyncSession, student: Student) -> FlowTemplate | None:
    """只读解析学生应使用的流程模板，不写 `student.template_id`。

    GET 接口必须走这里；模板绑定只在写路径由 ``ensure_progress_rows`` 落库。
    """
    if student.template_id:
        template = (
            await db.execute(select(FlowTemplate).where(FlowTemplate.id == student.template_id))
        ).scalar_one_or_none()
        if template is not None:
            return template
    return await get_active_template(db, student.campus_id)


async def ensure_progress_rows(db: AsyncSession, student: Student) -> FlowTemplate | None:
    """保证学生有一份与该模板节点对应的进度记录（新节点自动补齐）。

    仅允许写路径调用；并发首访时用 savepoint 吞掉唯一约束冲突，避免 500。
    """
    template = await resolve_template(db, student)
    if template is None:
        return None
    if student.template_id != template.id:
        student.template_id = template.id

    nodes = (
        await db.execute(
            select(FlowNode).where(FlowNode.template_id == template.id).order_by(FlowNode.order_no)
        )
    ).scalars().all()
    existing = {
        p.node_id
        for p in (
            await db.execute(
                select(StudentFlowProgress).where(StudentFlowProgress.student_id == student.id)
            )
        ).scalars().all()
    }
    missing = [node for node in nodes if node.id not in existing]
    if missing:
        try:
            async with db.begin_nested():
                db.add_all(
                    [
                        StudentFlowProgress(
                            student_id=student.id,
                            template_id=template.id,
                            node_id=node.id,
                            status="pending",
                        )
                        for node in missing
                    ]
                )
                await db.flush()
        except IntegrityError:
            # 另一个并发请求已经补齐；唯一约束保证不会重复，继续读取即可
            logger.info("进度行已被并发请求初始化 student=%s template=%s", student.id, template.id)
    return template


async def build_progress(db: AsyncSession, student: Student) -> ProgressOverview:
    template = await resolve_template(db, student)
    if template is None:
        return ProgressOverview()

    nodes = (
        await db.execute(
            select(FlowNode).where(FlowNode.template_id == template.id).order_by(FlowNode.order_no)
        )
    ).scalars().all()
    progress_rows = (
        await db.execute(
            select(StudentFlowProgress).where(StudentFlowProgress.student_id == student.id)
        )
    ).scalars().all()
    by_node = {p.node_id: p for p in progress_rows}

    deps: dict[uuid.UUID, list[str]] = {}
    code_by_id = {n.id: n.code for n in nodes}
    name_by_code = {n.code: n.name for n in nodes}
    dep_rows = (
        await db.execute(
            select(FlowNodeDependency).where(
                FlowNodeDependency.node_id.in_([n.id for n in nodes])
            )
        )
    ).scalars().all()
    for d in dep_rows:
        code = code_by_id.get(d.depends_on_node_id)
        # 依赖指向的节点已不在当前模板（历史版本遗留的孤儿依赖）时直接忽略，
        # 否则 status_by_code.get("") 永远不是已完成，该环节会被永久锁死。
        if code:
            deps.setdefault(d.node_id, []).append(code)

    point_ids = [n.checkin_point_id for n in nodes if n.checkin_point_id]
    point_names: dict[uuid.UUID, str] = {}
    if point_ids:
        rows = (
            await db.execute(select(CheckinPoint).where(CheckinPoint.id.in_(point_ids)))
        ).scalars().all()
        point_names = {p.id: p.name for p in rows}

    status_by_code = {
        n.code: (progress.status if (progress := by_node.get(n.id)) else "pending")
        for n in nodes
    }

    items: list[ProgressItem] = []
    required_total = 0
    completed = 0
    current_node_id = None
    for node in nodes:
        prog = by_node.get(node.id)
        status = prog.status if prog else "pending"
        blocked = [
            code
            for code in deps.get(node.id, [])
            if status_by_code.get(code) not in DONE_STATUSES
        ]
        # blocked_by 面向展示，返回中文环节名；blocked_by_codes 供逻辑判断
        blocked_names = [name_by_code.get(code, code) for code in blocked]
        can_submit = (
            not blocked
            and status in ("pending", "in_progress", "rejected")
            and node.node_type not in ("notice",)
        )
        if node.is_required:
            required_total += 1
            if status in DONE_STATUSES:
                completed += 1
        if current_node_id is None and can_submit and node.is_required:
            current_node_id = node.id
        items.append(
            ProgressItem(
                node_id=node.id,
                code=node.code,
                name=node.name,
                node_type=node.node_type,
                description=node.description,
                icon=node.icon,
                order_no=node.order_no,
                status=status,
                is_required=node.is_required,
                need_verify=node.need_verify,
                verifier_role=node.verifier_role,
                checkin_point_id=node.checkin_point_id,
                checkin_point_name=point_names.get(node.checkin_point_id, "") if node.checkin_point_id else "",
                estimated_minutes=node.estimated_minutes,
                blocked_by=blocked_names,
                blocked_by_codes=blocked,
                can_submit=can_submit,
                submitted_at=prog.submitted_at if prog else None,
                verified_at=prog.verified_at if prog else None,
                reject_reason=prog.reject_reason if prog else "",
                form_data=prog.form_data if prog else {},
                form_fields=node.form_fields or [],
                required_materials=node.required_materials or [],
                config=node.config or {},
            )
        )

    percent = int(round(completed / required_total * 100)) if required_total else 0
    return ProgressOverview(
        template_id=template.id,
        template_name=template.name,
        percent=percent,
        completed=completed,
        total=required_total,
        current_node_id=current_node_id,
        items=items,
    )


DORM_NODE_CODES = ("dorm", "dorm_confirm", "dormitory", "dormitory_confirm", "bed")


async def node_unlock_state(
    db: AsyncSession,
    student: Student,
    node_codes: tuple[str, ...] = DORM_NODE_CODES,
    keyword: str = "宿舍",
) -> tuple[bool, str]:
    """判断流程之外的业务入口（如线上选床）是否已解锁。

    返回 ``(是否解锁, 未解锁原因)``。模板中没有对应环节时视为不限制，
    避免学校关闭该环节后新生反而无法选床。
    """
    overview = await build_progress(db, student)
    item = next((i for i in overview.items if i.code in node_codes), None)
    if item is None and keyword:
        item = next((i for i in overview.items if keyword in (i.name or "")), None)
    if item is None:
        return True, ""
    if item.blocked_by:
        return False, f"请先完成「{'」「'.join(item.blocked_by)}」，再来选择宿舍床位"
    return True, ""


async def refresh_progress(db: AsyncSession, student: Student) -> ProgressOverview:
    """重算并回写进度，返回完整 overview。

    `build_progress` 一次要跑 4 个查询，而提交环节时调用方通常还需要 overview 本身。
    原先「先 refresh 再 build」等于把同样的计算跑两遍，高峰并发下是直接的时间翻倍。
    """
    await ensure_progress_rows(db, student)
    overview = await build_progress(db, student)
    student.progress_percent = overview.percent
    if overview.percent >= 100 and student.checkin_status != "checked_in":
        student.checkin_status = "checked_in"
        student.checkin_at = _now()
    elif overview.percent > 0 and student.checkin_status == "not_started":
        student.checkin_status = "in_progress"
    await db.flush()
    return overview


async def refresh_student_percent(db: AsyncSession, student: Student) -> int:
    return (await refresh_progress(db, student)).percent
