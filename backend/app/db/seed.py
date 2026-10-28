"""种子数据写入（幂等）。

多校架构下的两段式种子：

- ``seed_baseline``：权限、角色、平台超管。**不创建任何学校**，生产环境只跑这一段。
- ``seed_demo_school``：按需创建「启明大学」演示校（含院系、流程、地图、知识库、新生），
  仅用于本地演示与自动化测试。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import encrypt_field, hash_password, mask_id_card
from app.db import seed_data as D
from app.models import (
    Campus,
    CheckinPoint,
    Department,
    DormBuilding,
    Faq,
    FlowNode,
    FlowNodeDependency,
    FlowTemplate,
    KbDocument,
    Major,
    MapPoint,
    MapRoute,
    Notice,
    Permission,
    Role,
    School,
    Student,
    StudentFlowProgress,
    User,
)

logger = get_logger(__name__)


async def _upsert_permissions(db: AsyncSession) -> dict[str, Permission]:
    existing = {p.code: p for p in (await db.execute(select(Permission))).scalars().all()}
    for code, name, module in D.PERMISSIONS:
        if code not in existing:
            existing[code] = Permission(code=code, name=name, module=module)
            db.add(existing[code])
    await db.flush()
    return existing


async def _upsert_roles(db: AsyncSession, perms: dict[str, Permission]) -> dict[str, Role]:
    existing = {r.code: r for r in (await db.execute(select(Role))).scalars().all()}
    for item in D.ROLES:
        role = existing.get(item["code"])
        if role is None:
            role = Role(code=item["code"], name=item["name"], description=item["description"], is_builtin=True)
            db.add(role)
            existing[item["code"]] = role
        if item["permissions"] == ["*"]:
            role.permissions = list(perms.values())
        else:
            role.permissions = [perms[c] for c in item["permissions"] if c in perms]
    await db.flush()
    return existing


async def seed_baseline(db: AsyncSession) -> dict[str, Role]:
    """权限 + 角色 + 平台超管账号（不创建学校）。"""
    perms = await _upsert_permissions(db)
    roles = await _upsert_roles(db, perms)

    admin = (
        await db.execute(select(User).where(User.username == settings.DEFAULT_ADMIN_USERNAME))
    ).scalar_one_or_none()
    if admin is None:
        db.add(
            User(
                username=settings.DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                name="平台管理员",
                is_superuser=True,
                is_active=True,
                must_change_password=True,
                school_id=None,
                role_id=roles["super_admin"].id,
            )
        )
        logger.info("已创建平台超管账号：%s", settings.DEFAULT_ADMIN_USERNAME)
    await db.flush()
    return roles


async def run_seed(db: AsyncSession) -> None:
    """应用启动时的幂等种子（仅基线数据，不再自动建校）。"""
    await seed_baseline(db)


async def seed_demo_school(db: AsyncSession) -> School | None:
    """创建「启明大学」演示校；已存在则直接返回。"""
    existing = (
        await db.execute(select(School).where(School.code == D.SCHOOL["code"]))
    ).scalar_one_or_none()
    if existing is not None:
        logger.info("演示学校已存在：%s", existing.name)
        return existing

    roles = {r.code: r for r in (await db.execute(select(Role))).scalars().all()}
    if not roles:
        roles = await _upsert_roles(db, await _upsert_permissions(db))

    school = School(
        **{k: v for k, v in D.SCHOOL.items() if k not in ("report_start", "report_end")},
        report_start=date.fromisoformat(D.SCHOOL["report_start"]),
        report_end=date.fromisoformat(D.SCHOOL["report_end"]),
        status="active",
        initialized_at=date.today(),
        contact_name="学生工作处",
        contact_phone=D.SCHOOL["phone"],
    )
    db.add(school)
    await db.flush()
    sid = school.id

    # ---- 校区 ----
    campuses: dict[str, Campus] = {}
    for item in D.CAMPUSES:
        c = Campus(school_id=sid, **item)
        db.add(c)
        campuses[item["code"]] = c
    await db.flush()
    main = campuses["XL"]

    # ---- 院系与专业 ----
    dept_by_code: dict[str, Department] = {}
    for idx, (name, code, contact, phone, location, desc) in enumerate(D.DEPARTMENTS):
        d = Department(
            school_id=sid, campus_id=main.id, name=name, code=code, contact=contact,
            phone=phone, location=location, description=desc, sort_order=idx,
        )
        db.add(d)
        dept_by_code[code] = d
    await db.flush()

    major_by_name: dict[str, Major] = {}
    for dept_code, items in D.MAJORS.items():
        for idx, (name, code, level, duration, tuition) in enumerate(items):
            m = Major(
                department_id=dept_by_code[dept_code].id, name=name, code=code,
                level=level, duration=duration, tuition=tuition, sort_order=idx,
            )
            db.add(m)
            major_by_name[name] = m
    await db.flush()

    # ---- 报到点与宿舍 ----
    points: dict[str, CheckinPoint] = {}
    for name, code, ptype, addr, lng, lat, open_time, contact, phone in D.CHECKIN_POINTS:
        p = CheckinPoint(
            school_id=sid, campus_id=main.id, name=name, code=code, point_type=ptype,
            address=addr, longitude=lng, latitude=lat, open_time=open_time,
            contact=contact, phone=phone,
        )
        db.add(p)
        points[name] = p
    await db.flush()

    dorms: dict[str, DormBuilding] = {}
    for idx, (name, code, gender, floors, rooms, capacity) in enumerate(D.DORMS):
        b = DormBuilding(
            school_id=sid, campus_id=main.id, name=name, code=code, gender=gender,
            floors=floors, rooms=rooms, capacity=capacity, sort_order=idx,
            checkin_point_id=points["南门新生接待总站"].id,
            longitude=118.9561 + idx * 0.0008, latitude=32.1131 + (idx % 3) * 0.0006,
        )
        db.add(b)
        dorms[code] = b
    await db.flush()

    # ---- 房间与床位（供选床与现场分配演示）----
    from app.services.dorm import seed_rooms

    await seed_rooms(db, sid, main.id)

    # ---- 迎新流程模板 ----
    template = FlowTemplate(
        school_id=sid, campus_id=main.id, name="2026 级新生报到流程", code="freshman-2026",
        version=1, status="published", is_active=True, audience="all",
        description="覆盖线上信息确认、材料上传、宿舍确认、缴费与现场核验的完整报到链路。",
        published_at=datetime.now(UTC),
    )
    db.add(template)
    await db.flush()

    nodes: dict[str, FlowNode] = {}
    for item in D.flow_nodes():
        data = dict(item)
        code = data.pop("code")
        node = FlowNode(template_id=template.id, code=code, **data)
        if code == "verify":
            node.checkin_point_id = points["南门新生接待总站"].id
        if code == "material":
            node.checkin_point_id = None
        db.add(node)
        nodes[code] = node
    await db.flush()

    for node_code, dep_code in D.FLOW_DEPENDENCIES:
        db.add(FlowNodeDependency(node_id=nodes[node_code].id, depends_on_node_id=nodes[dep_code].id))
    await db.flush()

    # ---- 地图 ----
    map_points: dict[str, MapPoint] = {}
    for idx, (name, cat, lng, lat, desc, open_time, key_point) in enumerate(D.MAP_POINTS):
        mp = MapPoint(
            school_id=sid, campus_id=main.id, name=name, category=cat, longitude=lng,
            latitude=lat, description=desc, open_time=open_time, is_key_point=key_point,
            sort_order=idx, checkin_point_id=points[name].id if name in points else None,
        )
        db.add(mp)
        map_points[name] = mp
    await db.flush()

    from app.services.map_service import estimate_route

    for item in D.MAP_ROUTES:
        start = map_points[item["from"]]
        end = map_points[item["to"]]
        geometry = estimate_route(
            (start.longitude, start.latitude),
            (end.longitude, end.latitude),
            item["waypoints"],
            item["route_type"],
        )
        db.add(MapRoute(
            school_id=sid, campus_id=main.id, name=item["name"], route_type=item["route_type"],
            from_point_id=start.id, to_point_id=end.id,
            waypoints=item["waypoints"], distance_m=geometry["distance_m"],
            duration_min=geometry["duration_min"], polyline=geometry["polyline"],
            description=item["description"], steps=item["steps"],
            is_recommended=item["is_recommended"],
        ))

    # ---- 公告与 FAQ ----
    now = datetime.now(UTC)
    for title, summary, ntype, is_top, content in D.NOTICES:
        db.add(Notice(
            school_id=sid, campus_id=main.id, title=title, summary=summary,
            notice_type=ntype, is_top=is_top, status="published", content=content,
            published_at=now, author_name="学生工作处",
        ))
    for q, a, cat, kw, hot in D.FAQS:
        db.add(Faq(
            school_id=sid, campus_id=main.id, question=q, answer=a,
            category=cat, keywords=kw, is_hot=hot,
        ))

    # ---- 新生 ----
    progress_plan = ["completed", "verified", "completed", "submitted", "in_progress", "pending", "pending"]
    for idx, (no, name, gender, id_card, phone, dept_code, major, cls, dorm, room, bed) in enumerate(D.DEMO_STUDENTS):
        stu = Student(
            school_id=sid, campus_id=main.id, department_id=dept_by_code[dept_code].id,
            major_id=major_by_name[major].id, dorm_building_id=dorms[dorm].id,
            student_no=no, name=name, gender=gender,
            id_card_encrypted=encrypt_field(id_card), id_card_mask=mask_id_card(id_card),
            phone=phone, email=f"{no}@stu.qiming-demo.edu.cn", class_name=cls,
            room_no=room, bed_no=bed, template_id=template.id,
            password_hash=hash_password(no[-6:] + "Qm"), must_change_password=True,
            checkin_status="in_progress", progress_percent=45 + idx * 5,
            emergency_contact="家长", emergency_phone="13900000000",
        )
        db.add(stu)
        await db.flush()
        for n_idx, node in enumerate(nodes.values()):
            plan_status = progress_plan[min(n_idx, len(progress_plan) - 1)]
            if idx > 2 and n_idx > 1:
                plan_status = "pending"
            db.add(StudentFlowProgress(
                student_id=stu.id, template_id=template.id, node_id=node.id,
                status=plan_status,
                submitted_at=now if plan_status in ("submitted", "verified", "completed") else None,
                verified_at=now if plan_status in ("verified", "completed") else None,
            ))

    # ---- 学校管理员与辅导员 ----
    if roles.get("school_admin"):
        db.add(User(
            username="qmu_admin",
            password_hash=hash_password("School@12345"),
            name="启明大学管理员",
            is_active=True,
            school_id=sid,
            role_id=roles["school_admin"].id,
            campus_id=main.id,
            email="admin@qiming-demo.edu.cn",
        ))
    db.add(User(
        username="counselor01", password_hash=hash_password("Counselor@123"),
        name="王辅导员", is_active=True, role_id=roles["counselor"].id,
        school_id=sid, campus_id=main.id, department_id=dept_by_code["CS"].id,
        phone="13800001111",
    ))

    # ---- 演示知识库文档 ----
    kb_dir = settings.upload_path / "kb"
    kb_dir.mkdir(parents=True, exist_ok=True)
    for file_name, category, content in D.DEMO_DOCS:
        path = kb_dir / file_name
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        db.add(KbDocument(
            school_id=sid, campus_id=main.id, title=file_name.rsplit(".", 1)[0],
            category=category, file_name=file_name, file_path=str(path), file_type="md",
            file_size=len(content.encode("utf-8")), status="pending",
            checksum=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            char_count=len(content),
        ))

    await db.flush()
    logger.info(
        "演示学校写入完成：%s（院系 %s / 新生 %s）", school.name,
        len(dept_by_code), len(D.DEMO_STUDENTS),
    )
    return school
