"""把模拟学生数据包导入数据库，并启用各校流程、模拟报到进度。

用法：
    # 导入 7 所学校（每校 100 人），并给 20% 学生模拟「已报到」
    python scripts/seed_mock_students.py

    # 只处理两所，不模拟进度
    python scripts/seed_mock_students.py --codes FJUT,XMU --simulate 0

执行顺序（有意为之）：
1. 首轮导入：建院系/宿舍/流程/学生。此时模板还没启用，学生拿不到 template_id；
2. 启用各校最新模板；
3. 二轮导入：学生已存在，导入器会补建缺失的流程进度节点；
4. 按比例推进部分学生的进度，让报表与大屏有真实分布。
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update  # noqa: E402

from app.db.session import session_scope  # noqa: E402
from app.models import FlowNode, FlowTemplate, School, Student, StudentFlowProgress  # noqa: E402
from app.services.school_import import import_directory  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "schools"
ALL_CODES = ["QZTC", "FJUT", "FAFU", "FZU", "HQU", "JMU", "XMU"]


async def activate_flow(db, school: School) -> str:
    """启用该校最新模板，其余置为未激活。"""
    templates = (
        await db.execute(
            select(FlowTemplate)
            .where(FlowTemplate.school_id == school.id)
            .order_by(FlowTemplate.created_at.desc())
        )
    ).scalars().all()
    if not templates:
        return ""
    await db.execute(
        update(FlowTemplate).where(FlowTemplate.school_id == school.id).values(is_active=False)
    )
    latest = templates[0]
    latest.is_active = True
    latest.status = "published"
    await db.flush()
    return latest.name


async def simulate_progress(db, school: School, ratio: float) -> dict[str, int]:
    """按比例把学生推进到「已报到 / 进行中」，用于演示报表分布。"""
    students = (
        await db.execute(select(Student).where(Student.school_id == school.id).order_by(Student.student_no))
    ).scalars().all()
    if not students:
        return {"checked_in": 0, "in_progress": 0, "not_started": 0}

    rows = (
        await db.execute(
            select(StudentFlowProgress, FlowNode.order_no)
            .join(FlowNode, FlowNode.id == StudentFlowProgress.node_id)
            .where(StudentFlowProgress.student_id.in_([s.id for s in students]))
            .order_by(StudentFlowProgress.student_id, FlowNode.order_no)
        )
    ).all()
    grouped: dict[str, list[StudentFlowProgress]] = {}
    for progress, _order in rows:
        grouped.setdefault(str(progress.student_id), []).append(progress)

    rng = random.Random(f"progress-{school.code}")
    order = students[:]
    rng.shuffle(order)
    done_edge = int(len(order) * ratio)
    mid_edge = int(len(order) * ratio * 1.8)

    stat = {"checked_in": 0, "in_progress": 0, "not_started": 0}
    for index, student in enumerate(order):
        nodes = grouped.get(str(student.id), [])
        if index < done_edge:
            for node in nodes:
                node.status = "completed"
            student.checkin_status = "checked_in"
            student.progress_percent = 100
            stat["checked_in"] += 1
        elif index < mid_edge:
            half = max(len(nodes) // 2, 1)
            for node in nodes[:half]:
                node.status = "completed"
            student.checkin_status = "in_progress"
            student.progress_percent = int(half / len(nodes) * 100) if nodes else 0
            stat["in_progress"] += 1
        else:
            student.checkin_status = "not_started"
            student.progress_percent = 0
            stat["not_started"] += 1
    await db.flush()
    return stat


async def main(codes: list[str], simulate: float) -> int:
    print(f"== 1/4 首轮导入：{', '.join(codes)}")
    first = await import_directory(ROOT, only=codes, update=True)
    failed = [item for item in first if item.status == "failed"]
    for item in first:
        counts = {name: section.created for name, section in item.sections.items() if section.created}
        print(f"  {item.code:<5}{item.status:<8}{counts or '无新增'}")
        for err in item.errors[:3]:
            print(f"    ! {err}")

    print("== 2/4 启用各校流程模板")
    async with session_scope() as db:
        for code in codes:
            school = (
                await db.execute(select(School).where(School.code == code))
            ).scalar_one_or_none()
            if school is None:
                print(f"  {code}: 学校不存在，跳过")
                continue
            name = await activate_flow(db, school)
            print(f"  {code}: {name or '没有流程模板'}")

    print("== 3/4 二轮导入：补建学生流程进度")
    second = await import_directory(ROOT, only=codes, update=True)
    for item in second:
        progress = item.sections.get("students")
        print(f"  {item.code:<5}学生段 更新 {progress.updated if progress else 0}")

    if simulate > 0:
        print(f"== 4/4 模拟报到进度（每校约 {int(simulate * 100)}% 已报到）")
        async with session_scope() as db:
            for code in codes:
                school = (
                    await db.execute(select(School).where(School.code == code))
                ).scalar_one_or_none()
                if school is None:
                    continue
                stat = await simulate_progress(db, school, simulate)
                print(f"  {code:<5}已报到 {stat['checked_in']} 进行中 {stat['in_progress']} 未开始 {stat['not_started']}")
    else:
        print("== 4/4 跳过进度模拟")

    if failed:
        print(f"失败 {len(failed)} 所：" + ", ".join(item.code for item in failed))
        return 1
    print("完成")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="导入模拟学生并启用流程")
    parser.add_argument("--codes", default=",".join(ALL_CODES), help="学校代码，逗号分隔")
    parser.add_argument("--simulate", type=float, default=0.2, help="已报到学生比例，0 表示不模拟")
    args = parser.parse_args()
    codes = [c.strip().upper() for c in args.codes.split(",") if c.strip()]
    raise SystemExit(asyncio.run(main(codes, args.simulate)))
