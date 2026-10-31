"""准备浏览器全流程测试所需的账号与学生（只写 review-e2e.db 副本）。

- ui_admin：校级管理员，must_change_password=True，用于验证首次登录强制改密；
- 202601Q001：主学生，已激活、密码 Review@2026，材料/核验/床位重置为可重跑；
- UIACT2026：待激活学生，用于 H5 激活页；
- UIPWD2026：已激活但 must_change_password=True，用于 H5 改密页。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DB = BACKEND / "data" / "review-e2e.db"
RESULT = BACKEND.parent / "results" / "e2e-20261026" / "fixtures.json"

sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.as_posix()}"

from sqlalchemy import delete, select, update  # noqa: E402

from app.core.security import encrypt_field, hash_password, mask_id_card  # noqa: E402
from app.db.session import SessionFactory  # noqa: E402
from app.models import (  # noqa: E402
    Campus,
    Department,
    DormBed,
    FlowNode,
    Material,
    Role,
    School,
    Student,
    StudentFlowProgress,
    User,
)


async def main() -> None:
    async with SessionFactory() as db:
        school = (
            await db.execute(select(School).where(School.code == "QZTC"))
        ).scalar_one_or_none()
        if school is None:
            raise SystemExit("QZTC 不存在，请先准备演示库")
        campus = (
            await db.execute(
                select(Campus).where(Campus.school_id == school.id).order_by(Campus.sort_order)
            )
        ).scalars().first()
        dept = (
            await db.execute(select(Department).where(Department.school_id == school.id))
        ).scalars().first()
        role = (
            await db.execute(select(Role).where(Role.code == "school_admin"))
        ).scalar_one_or_none()

        # 平台超管：E2E 用它建立浏览器登录态，不能停在强制改密页
        platform = (
            await db.execute(select(User).where(User.username == "admin"))
        ).scalar_one_or_none()
        if platform is None:
            raise SystemExit("admin 不存在")
        platform.must_change_password = False
        platform.is_active = True

        # 校级管理员：首次登录必须改密
        admin = (
            await db.execute(select(User).where(User.username == "ui_admin"))
        ).scalar_one_or_none()
        if admin is None:
            admin = User(username="ui_admin", name="UI 评审管理员", school_id=school.id)
            db.add(admin)
        admin.password_hash = hash_password("UiAdmin@12345")
        admin.must_change_password = True
        admin.is_active = True
        admin.is_superuser = False
        admin.school_id = school.id
        admin.role_id = role.id if role else None
        admin.campus_id = campus.id if campus else None

        # 主学生：激活、固定密码、清空材料/进度/床位
        main = (
            await db.execute(select(Student).where(Student.student_no == "202601Q001"))
        ).scalar_one_or_none()
        if main is None:
            raise SystemExit("202601Q001 不存在")
        main.password_hash = hash_password("Review@2026")
        main.activated_at = datetime.now(UTC)
        main.must_change_password = False
        main.is_active = True
        main.consent_at = datetime.now(UTC)
        main.consent_version = "v1"
        main.progress_percent = 15
        main.checkin_status = "in_progress"
        await db.execute(delete(Material).where(Material.student_id == main.id))
        # 前置的信息确认环节保持已完成，材料环节才允许提交
        await db.execute(
            update(StudentFlowProgress)
            .where(
                StudentFlowProgress.student_id == main.id,
                StudentFlowProgress.node_id.in_(
                    select(FlowNode.id).where(FlowNode.code == "info")
                ),
            )
            .values(status="completed", submitted_at=datetime.now(UTC), verified_at=None)
        )
        # 现场核销只依赖 verify 环节：把它之前的环节全部置为已完成，保证可重复触发
        verify_node = (
            await db.execute(
                select(FlowNode).where(
                    FlowNode.code == "verify",
                    FlowNode.template_id == main.template_id,
                )
            )
        ).scalars().first()
        if verify_node is not None:
            await db.execute(
                update(StudentFlowProgress)
                .where(
                    StudentFlowProgress.student_id == main.id,
                    StudentFlowProgress.node_id.in_(
                        select(FlowNode.id).where(
                            FlowNode.template_id == main.template_id,
                            FlowNode.order_no < verify_node.order_no,
                        )
                    ),
                )
                .values(
                    status="completed",
                    submitted_at=datetime.now(UTC),
                    verified_at=datetime.now(UTC),
                )
            )
            await db.execute(
                update(StudentFlowProgress)
                .where(
                    StudentFlowProgress.student_id == main.id,
                    StudentFlowProgress.node_id == verify_node.id,
                )
                .values(
                    status="pending",
                    submitted_at=None,
                    verified_at=None,
                    verifier_id=None,
                    verifier_name="",
                    reject_reason="",
                )
            )
        reset_nodes = select(FlowNode.id).where(FlowNode.code.in_(["material", "verify"]))
        await db.execute(
            update(StudentFlowProgress)
            .where(
                StudentFlowProgress.student_id == main.id,
                StudentFlowProgress.node_id.in_(reset_nodes),
            )
            .values(
                status="pending",
                submitted_at=None,
                verified_at=None,
                verifier_id=None,
                verifier_name="",
                reject_reason="",
                remark="",
            )
        )
        await db.execute(
            update(DormBed)
            .where((DormBed.student_id == main.id) | (DormBed.locked_by == main.id))
            .values(status="free", student_id=None, locked_by=None, locked_until=None)
        )

        # 待激活学生
        act = (
            await db.execute(select(Student).where(Student.student_no == "UIACT2026"))
        ).scalar_one_or_none()
        if act is None:
            act = Student(
                school_id=school.id,
                campus_id=campus.id if campus else None,
                department_id=dept.id if dept else None,
                student_no="UIACT2026",
                name="待激活学生",
                gender="男",
                id_card_encrypted=encrypt_field("350500200801011234"),
                id_card_mask=mask_id_card("350500200801011234"),
            )
            db.add(act)
        act.password_hash = hash_password("UiAct@12345")
        act.activated_at = None
        act.must_change_password = True
        act.is_active = True

        # 已激活但需改密的学生
        pwd = (
            await db.execute(select(Student).where(Student.student_no == "UIPWD2026"))
        ).scalar_one_or_none()
        if pwd is None:
            pwd = Student(
                school_id=school.id,
                campus_id=campus.id if campus else None,
                department_id=dept.id if dept else None,
                student_no="UIPWD2026",
                name="改密学生",
                gender="女",
                id_card_encrypted="",
                id_card_mask="",
            )
            db.add(pwd)
        pwd.password_hash = hash_password("UiPwd@12345")
        pwd.activated_at = datetime.now(UTC)
        pwd.must_change_password = True
        pwd.is_active = True

        await db.commit()
        RESULT.parent.mkdir(parents=True, exist_ok=True)
        RESULT.write_text(
            json.dumps(
                {
                    "school_id": str(school.id),
                    "school_name": school.name,
                    "campus_id": str(campus.id) if campus else "",
                    "admin_username": "ui_admin",
                    "admin_password": "UiAdmin@12345",
                    "admin_new_password": "UiAdmin@2026",
                    "student_no": "202601Q001",
                    "student_password": "Review@2026",
                    "activate_no": "UIACT2026",
                    "activate_name": "待激活学生",
                    "activate_password": "UiAct@2026",
                    "password_student_no": "UIPWD2026",
                    "password_student_password": "UiPwd@12345",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print("fixtures ready")


if __name__ == "__main__":
    asyncio.run(main())
