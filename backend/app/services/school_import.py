"""学校数据包分段导入。

设计要点：
1. 复用 `provision.create_school()` 建校（内部 commit），因此每段都必须幂等、可续跑；
2. 幂等键按表定义（学校 code、院系 name、专业 name、宿舍楼 name、点位 name、FAQ question、学号），
   重复执行只补缺失项，不产生重复记录；
3. 学生段最后执行，保证院系/专业/宿舍已存在，否则会落成「未分配院系」。
"""

from __future__ import annotations

import secrets
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import hash_password
from app.db.session import session_scope
from app.models import (
    Campus,
    Department,
    DormBuilding,
    Faq,
    FlowTemplate,
    KbDocument,
    Major,
    MapPoint,
    MapRoute,
    Role,
    School,
    User,
)
from app.models import (
    School as SchoolModel,
)
from app.schemas.school import SchoolCampusIn, SchoolCreate
from app.schemas.school_pack import (
    AdminCredential,
    ImportResult,
    PackFlow,
    SchoolPack,
    SectionResult,
)
from app.services.audit import log_action
from app.services.dorm import seed_rooms
from app.services.flow_service import replace_nodes
from app.services.import_service import import_students
from app.services.map_service import estimate_route
from app.services.provision import create_school

logger = get_logger(__name__)


def _res(code: str, name: str = "") -> ImportResult:
    return ImportResult(code=code, name=name)


async def _section(result: ImportResult, name: str, fn) -> None:
    """执行一段，异常不打断整校导入。"""
    try:
        result.sections[name] = await fn()
    except Exception as exc:  # noqa: BLE001 - 逐段容错，错误进报告
        logger.exception("导入段失败 school=%s section=%s", result.code, name)
        result.sections[name] = SectionResult(failed=1, note=str(exc)[:200])
        result.errors.append(f"{name}: {exc}")


# ---------------- 各段实现 ----------------


async def _ensure_school(db: AsyncSession, pack: SchoolPack, operator: User, update: bool) -> tuple[School, bool]:
    """返回 (学校, 是否新建)。已存在时按 update 决定是否覆盖基础信息。"""
    meta = pack.meta
    school = (
        await db.execute(select(School).where(School.code == meta.code))
    ).scalar_one_or_none()

    if school is None:
        payload = SchoolCreate(
            name=meta.name, code=meta.code, short_name=meta.short_name,
            intro=meta.intro or f"{meta.name}位于{meta.city or meta.province}。",
            address=meta.address, website=meta.website,
            phone=meta.hotline, hotline=meta.hotline,
            theme_color=meta.theme_color,
            welcome_text=f"欢迎你，{meta.name}新同学！",
            report_start=meta.report_start, report_end=meta.report_end,
            status="active", template_key=meta.template_key,
            init_mode="blank",  # 组织/流程/FAQ 由数据包提供，不要模板兜底数据
            campuses=[
                SchoolCampusIn(
                    name=c.name, code=c.code, address=c.address,
                    longitude=c.longitude, latitude=c.latitude, zoom=c.zoom,
                    base_map_image=c.base_map_image,
                    map_min_lng=c.map_min_lng, map_min_lat=c.map_min_lat,
                    map_max_lng=c.map_max_lng, map_max_lat=c.map_max_lat,
                )
                for c in meta.campuses
            ],
        )
        info = await create_school(db, payload, operator=operator)
        school = await db.get(School, uuid.UUID(info["school_id"]))
        return school, True  # type: ignore[return-value]

    if update:
        school.name = meta.name
        school.short_name = meta.short_name or school.short_name
        school.intro = meta.intro or school.intro
        school.address = meta.address or school.address
        school.website = meta.website or school.website
        school.hotline = meta.hotline or school.hotline
        school.theme_color = meta.theme_color or school.theme_color
        school.template_key = meta.template_key
        if meta.report_start:
            school.report_start = meta.report_start
        if meta.report_end:
            school.report_end = meta.report_end
        await db.flush()
    return school, False


async def _main_campus(db: AsyncSession, school: School, pack: SchoolPack) -> Campus:
    campus = (
        await db.execute(
            select(Campus)
            .where(Campus.school_id == school.id, Campus.is_main.is_(True))
        )
    ).scalars().first()
    if campus is None:
        campus = (
            await db.execute(select(Campus).where(Campus.school_id == school.id))
        ).scalars().first()
    if campus is None:
        raise RuntimeError("学校没有可用校区")
    # 数据包更新时同步底图配置，避免「图片在 public 下但校区没挂上」的回退到高德
    if pack.meta.campuses:
        first = pack.meta.campuses[0]
        old_image = campus.base_map_image
        if first.base_map_image:
            campus.base_map_image = first.base_map_image
        for attr in ("map_min_lng", "map_min_lat", "map_max_lng", "map_max_lat"):
            value = getattr(first, attr)
            if value is not None:
                setattr(campus, attr, value)
        # 底图与四个边界同时给出才算一次完整校准；只换图不换边界时保留旧标记，
        # 让前端能识别“底图已更换、待重新校准”。
        has_bounds = all(
            getattr(first, attr) is not None
            for attr in ("map_min_lng", "map_min_lat", "map_max_lng", "map_max_lat")
        )
        if first.base_map_image and has_bounds:
            campus.map_calibrated_image = first.base_map_image
        elif (
            first.base_map_image
            and first.base_map_image != old_image
            and not campus.map_calibrated_image
        ):
            campus.map_calibrated_image = old_image
    return campus


async def _import_departments(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    stat = SectionResult()
    existing_depts = {
        d.name: d
        for d in (
            await db.execute(select(Department).where(Department.school_id == school.id))
        ).scalars().all()
    }
    existing_majors = {
        (m.department_id, m.name)
        for m in (
            await db.execute(
                select(Major).join(Department, Department.id == Major.department_id)
                .where(Department.school_id == school.id)
            )
        ).scalars().all()
    }

    for order, row in enumerate(pack.departments):
        dept = existing_depts.get(row.department)
        if dept is None:
            dept = Department(
                school_id=school.id, campus_id=campus.id, name=row.department,
                code=row.department[:20], sort_order=order,
                description="由数据包导入，可在组织架构中调整",
            )
            db.add(dept)
            await db.flush()
            existing_depts[row.department] = dept
            stat.created += 1
        else:
            stat.skipped += 1

        if row.major and (dept.id, row.major) not in existing_majors:
            db.add(Major(
                department_id=dept.id, name=row.major, level=row.level,
                duration=row.duration, code=f"{dept.code[:8]}{len(existing_majors) + 1:02d}"[:40],
                sort_order=len(existing_majors),
            ))
            existing_majors.add((dept.id, row.major))
            stat.created += 1

    await db.flush()
    return stat


async def _import_dorms(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    stat = SectionResult()
    existing = {
        b.name: b
        for b in (
            await db.execute(select(DormBuilding).where(DormBuilding.school_id == school.id))
        ).scalars().all()
    }
    for idx, row in enumerate(pack.dorms):
        building = existing.get(row.building)
        if building is None:
            building = DormBuilding(
                school_id=school.id, campus_id=campus.id, name=row.building,
                code=row.code or f"D{idx + 1:02d}", gender=row.gender,
                floors=row.floors,
                rooms=row.floors * row.rooms_per_floor,
                capacity=row.floors * row.rooms_per_floor * row.beds_per_room,
                sort_order=idx,
                description="由数据包导入，房间结构为示意值，需后勤确认",
            )
            db.add(building)
            await db.flush()
            existing[row.building] = building
            stat.created += 1
        else:
            stat.skipped += 1

        beds = await seed_rooms(
            db, school.id, campus.id,
            building_id=building.id,
            rooms_per_floor=row.rooms_per_floor,
            beds_per_room=row.beds_per_room,
        )
        stat.created += 0 if beds == 0 else 0
        stat.note = f"床位累计 {beds}"
    await db.flush()
    return stat


async def _import_flow(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    stat = SectionResult()
    flow: PackFlow | None = pack.flow
    if flow is None or not flow.nodes:
        stat.skipped = 1
        stat.note = "数据包未提供流程"
        return stat

    template = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.campus_id == campus.id, FlowTemplate.code == flow.code
            )
        )
    ).scalars().first()
    if template is None:
        template = FlowTemplate(
            school_id=school.id, campus_id=campus.id, name=flow.name, code=flow.code,
            version=flow.version, status="published", is_active=False,
            description=flow.description, audience="all",
        )
        db.add(template)
        await db.flush()
        stat.created += 1
    else:
        stat.skipped += 1

    from app.schemas.flow import FlowNodeIn

    await replace_nodes(db, template, [FlowNodeIn(**node) for node in flow.nodes])
    template.status = "published"
    template.is_active = True
    # 同校区只允许一个启用模板
    others = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.campus_id == campus.id, FlowTemplate.id != template.id,
                FlowTemplate.is_active.is_(True),
            )
        )
    ).scalars().all()
    for other in others:
        other.is_active = False
    await db.flush()
    stat.note = f"{len(flow.nodes)} 个环节，已发布启用"
    return stat


async def _import_map(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    stat = SectionResult()
    if pack.map is None:
        stat.skipped = 1
        return stat

    existing_points = {
        p.name: p
        for p in (
            await db.execute(select(MapPoint).where(MapPoint.campus_id == campus.id))
        ).scalars().all()
    }
    for idx, point in enumerate(pack.map.points):
        if point.name in existing_points:
            stat.skipped += 1
            continue
        row = MapPoint(
            school_id=school.id, campus_id=campus.id, name=point.name,
            category=point.category, longitude=point.longitude, latitude=point.latitude,
            address=point.address, description=point.description, open_time=point.open_time,
            tags=point.tags, is_key_point=point.is_key_point, is_public=True, sort_order=idx,
        )
        db.add(row)
        existing_points[point.name] = row
        stat.created += 1
    await db.flush()

    existing_routes = {
        r.name for r in (
            await db.execute(select(MapRoute).where(MapRoute.campus_id == campus.id))
        ).scalars().all()
    }
    for route in pack.map.routes:
        if route.name in existing_routes:
            stat.skipped += 1
            continue
        start = existing_points.get(route.from_point)
        end = existing_points.get(route.to_point)
        if start is None or end is None:
            stat.failed += 1
            continue
        geometry = estimate_route(
            (start.longitude, start.latitude),
            (end.longitude, end.latitude),
            route.waypoints, route.route_type,
        )
        db.add(MapRoute(
            school_id=school.id, campus_id=campus.id, name=route.name,
            route_type=route.route_type, from_point_id=start.id, to_point_id=end.id,
            waypoints=route.waypoints, polyline=geometry["polyline"],
            distance_m=geometry["distance_m"], duration_min=geometry["duration_min"],
            description=route.description, steps=route.steps,
            is_recommended=route.is_recommended, is_active=True,
        ))
        existing_routes.add(route.name)
        stat.created += 1
    await db.flush()
    return stat


async def _import_faqs(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    stat = SectionResult()
    existing = set(
        (await db.execute(select(Faq.question).where(Faq.school_id == school.id))).scalars().all()
    )
    for idx, faq in enumerate(pack.faqs):
        if faq.question in existing:
            stat.skipped += 1
            continue
        db.add(Faq(
            school_id=school.id, campus_id=campus.id, question=faq.question,
            answer=faq.answer, category=faq.category, keywords=faq.keywords,
            is_hot=faq.is_hot, is_active=True, sort_order=idx,
        ))
        existing.add(faq.question)
        stat.created += 1
    await db.flush()
    return stat


async def _import_guide(db: AsyncSession, school: School, campus: Campus, pack: SchoolPack) -> SectionResult:
    """报到指南写入知识库；正文由公开信息整理，索引另行触发。"""
    stat = SectionResult()
    if not pack.guide.strip():
        stat.skipped = 1
        return stat

    title = f"{pack.meta.name}新生报到指南（公开信息整理）"
    from app.core.config import settings

    # 索引器按绝对路径读文件（与手动上传保持一致）
    abs_path = Path(settings.upload_path) / "kb" / pack.code.lower() / "guide.md"
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_text(pack.guide, encoding="utf-8")

    doc = (
        await db.execute(
            select(KbDocument).where(KbDocument.school_id == school.id, KbDocument.title == title)
        )
    ).scalars().first()

    if doc is not None:
        # 自我修复：路径不对或文件丢失时回写，保证重跑可用
        if doc.file_path != str(abs_path):
            doc.file_path = str(abs_path)
            doc.status = "pending"
            doc.char_count = len(pack.guide)
            stat.updated += 1
        else:
            stat.skipped += 1
        return stat

    db.add(KbDocument(
        school_id=school.id, campus_id=campus.id, title=title,
        category="报到流程", file_name="guide.md", file_path=str(abs_path),
        file_type="md", status="pending", char_count=len(pack.guide),
        is_enabled=True,
    ))
    await db.flush()
    stat.created += 1
    stat.note = f"{len(pack.guide)} 字，待建立索引"
    return stat


async def _import_students(
    db: AsyncSession, school: School, campus: Campus, pack: SchoolPack,
) -> SectionResult:
    stat = SectionResult()
    if not pack.students:
        stat.skipped = 1
        return stat

    import csv
    import io

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["学号", "姓名", "性别", "院系", "专业", "班级", "手机号", "宿舍楼", "身份证"])
    for s in pack.students:
        writer.writerow([
            s.student_no, s.name, s.gender, s.department, s.major,
            s.class_name, s.phone, s.dorm_building, s.id_card,
        ])

    template = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.campus_id == campus.id, FlowTemplate.is_active.is_(True)
            )
        )
    ).scalars().first()

    res = await import_students(
        db,
        school_id=school.id,
        campus_id=campus.id,
        filename="students.csv",
        blob=buf.getvalue().encode("utf-8"),
        template_id=template.id if template else None,
    )
    stat.created = int(res.get("created", 0))
    stat.updated = int(res.get("updated", 0))
    stat.failed = int(res.get("failed", 0))
    stat.note = "演示数据（姓名/手机号为构造值）"
    return stat


# ---------------- 编排 ----------------


async def _ensure_admin(
    db: AsyncSession,
    school: School,
    campus: Campus,
    pack: SchoolPack,
    admin_password: str | None,
    result: ImportResult,
) -> SectionResult:
    """按 meta.admin 创建首任管理员；密码未指定时随机生成，仅返回一次。"""
    stat = SectionResult()
    spec = pack.meta.admin
    if spec is None:
        stat.skipped = 1
        stat.note = "数据包未声明管理员"
        return stat

    taken = (
        await db.execute(select(User.id).where(User.username == spec.username))
    ).scalar_one_or_none()
    if taken is not None:
        stat.skipped = 1
        stat.note = f"账号 {spec.username} 已存在，跳过"
        return stat

    password = admin_password or secrets.token_urlsafe(9)
    role = (await db.execute(select(Role).where(Role.code == "school_admin"))).scalars().first()
    db.add(
        User(
            username=spec.username,
            password_hash=hash_password(password),
            name=spec.name or f"{school.short_name or school.name}管理员",
            phone=spec.phone,
            school_id=school.id,
            role_id=role.id if role else None,
            campus_id=campus.id,
            must_change_password=True,
        )
    )
    await db.flush()
    result.admin = AdminCredential(
        username=spec.username, password=password, generated=admin_password is None
    )
    stat.created = 1
    stat.note = "密码仅显示一次，首次登录必须改密"
    return stat


async def _preview_admin(db: AsyncSession, pack: SchoolPack) -> str:
    spec = pack.meta.admin
    if spec is None:
        return ""
    taken = (
        await db.execute(select(User.id).where(User.username == spec.username))
    ).scalar_one_or_none()
    if taken is not None:
        return f"账号 {spec.username} 已存在，导入时将跳过"
    return f"将创建管理员 {spec.username}"


async def import_pack(
    db: AsyncSession,
    pack: SchoolPack,
    *,
    operator: User,
    update: bool = False,
    admin_password: str | None = None,
) -> ImportResult:
    result = _res(pack.code, pack.meta.name)

    async def ensure() -> SectionResult:
        school, created = await _ensure_school(db, pack, operator, update)
        result.school_id = school.id
        result.status = "created" if created else ("updated" if update else "skipped")
        return SectionResult(created=1 if created else 0, updated=0 if created else 1)

    await _section(result, "school", ensure)
    school = (
        await db.execute(select(SchoolModel).where(SchoolModel.code == pack.code))
    ).scalar_one_or_none()
    if school is None:
        result.status = "failed"
        result.errors.append("学校创建失败，后续段落跳过")
        return result

    campus = await _main_campus(db, school, pack)

    await _section(result, "departments", lambda: _import_departments(db, school, campus, pack))
    await _section(result, "dorms", lambda: _import_dorms(db, school, campus, pack))
    await _section(result, "flow", lambda: _import_flow(db, school, campus, pack))
    await _section(result, "map", lambda: _import_map(db, school, campus, pack))
    await _section(result, "faqs", lambda: _import_faqs(db, school, campus, pack))
    await _section(result, "guide", lambda: _import_guide(db, school, campus, pack))
    await _section(result, "students", lambda: _import_students(db, school, campus, pack))
    await _section(
        result,
        "admin",
        lambda: _ensure_admin(db, school, campus, pack, admin_password, result),
    )

    await log_action(
        db, action="import_school_pack", module="platform", target=school.name,
        detail={
            "code": pack.code,
            "sections": {k: v.model_dump() for k, v in result.sections.items()},
        },
        user=operator, school_id=school.id, school_name=school.name,
    )
    await db.commit()
    return result


async def import_packs(
    db: AsyncSession,
    packs: list[SchoolPack],
    *,
    operator: User | None,
    update: bool = False,
    dry_run: bool = False,
    admin_password: str | None = None,
) -> list[ImportResult]:
    """批量导入；dry-run 只校验（含管理员账号冲突），不写库。

    API 与 CLI 共用这一条实现：前者传请求上下文里的 db 与当前用户，
    后者在 session_scope 里自己查操作账号。
    """
    from app.services.school_pack import validate_pack

    results: list[ImportResult] = []
    for pack in packs:
        validation = validate_pack(pack)

        if dry_run:
            item = _res(pack.code, pack.meta.name)
            item.status = "skipped" if validation.ok else "failed"
            item.errors = [f"{i.section}: {i.message}" for i in validation.errors]
            item.sections["validate"] = SectionResult(
                created=0,
                failed=len(validation.errors),
                note=f"{len(validation.pendings)} 项待确认",
            )
            note = await _preview_admin(db, pack)
            if note:
                item.sections["admin"] = SectionResult(skipped=1, note=note)
            results.append(item)
            continue

        if not validation.ok:
            item = _res(pack.code, pack.meta.name)
            item.status = "failed"
            item.errors = [f"{i.section}: {i.message}" for i in validation.errors]
            results.append(item)
            continue

        if operator is None:
            raise RuntimeError("导入需要平台超管账号")

        results.append(
            await import_pack(
                db,
                pack,
                operator=operator,
                update=update,
                admin_password=admin_password,
            )
        )
    return results


async def import_directory(
    root: Path, *, operator_username: str = "admin", only: list[str] | None = None,
    update: bool = False, dry_run: bool = False, admin_password: str | None = None,
) -> list[ImportResult]:
    """批量导入整个目录。dry-run 只校验不写库。"""
    from app.services.school_pack import load_all

    packs = load_all(root, only=only)
    async with session_scope() as db:
        operator = (
            await db.execute(select(User).where(User.username == operator_username))
        ).scalar_one_or_none()
        if operator is None and not dry_run:
            raise RuntimeError(f"操作账号 {operator_username} 不存在，请先创建平台超管")

        return await import_packs(
            db,
            packs,
            operator=operator,
            update=update,
            dry_run=dry_run,
            admin_password=admin_password,
        )
