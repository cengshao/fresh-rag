"""学校配置克隆：把一所学校的组织架构、流程、地图、FAQ 复制到另一所学校。

要点：
- 复制前显式分配新 UUID 并建立 ``old_id → new_id`` 映射，避免依赖 flush 时机；
- 每类对象写完即 flush，保证外键父记录先于子记录存在；
- 流程节点分两轮写入（先建节点拿新 id，再补依赖边）；
- 地图路线的起终点、节点关联的报到点全部重映射；
- 系统参数跳过 ``is_secret`` 与含 key/secret 的敏感项，避免把别校密钥带过去。
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import (
    CheckinPoint,
    Department,
    DormBuilding,
    Faq,
    FlowNode,
    FlowNodeDependency,
    FlowTemplate,
    Major,
    MapPoint,
    MapRoute,
    Notice,
    SystemConfig,
)

logger = get_logger(__name__)

SECRET_HINTS = ("key", "secret", "token", "password")


async def clone_school_config(
    db: AsyncSession,
    *,
    source_school_id: uuid.UUID,
    target_school_id: uuid.UUID,
    target_campus_id: uuid.UUID,
) -> dict[str, int]:
    stats = {
        "departments": 0, "majors": 0, "dorms": 0, "checkin_points": 0,
        "flow_templates": 0, "flow_nodes": 0, "map_points": 0, "map_routes": 0,
        "faqs": 0, "notices": 0, "configs": 0,
    }

    # ---- 报到点 ----
    point_map: dict[uuid.UUID, uuid.UUID] = {}
    src_points = (
        await db.execute(select(CheckinPoint).where(CheckinPoint.school_id == source_school_id))
    ).scalars().all()
    for p in src_points:
        new_id = uuid.uuid4()
        point_map[p.id] = new_id
        db.add(CheckinPoint(
            id=new_id, school_id=target_school_id, campus_id=target_campus_id, name=p.name,
            code=p.code, point_type=p.point_type, address=p.address, longitude=p.longitude,
            latitude=p.latitude, open_time=p.open_time, contact=p.contact, phone=p.phone,
            description=p.description, sort_order=p.sort_order, is_active=p.is_active,
        ))
    await db.flush()
    stats["checkin_points"] = len(point_map)

    # ---- 院系与专业 ----
    dept_map: dict[uuid.UUID, uuid.UUID] = {}
    src_depts = (
        await db.execute(select(Department).where(Department.school_id == source_school_id))
    ).scalars().all()
    for d in src_depts:
        new_id = uuid.uuid4()
        dept_map[d.id] = new_id
        db.add(Department(
            id=new_id, school_id=target_school_id, campus_id=target_campus_id, name=d.name,
            code=d.code, contact=d.contact, phone=d.phone, location=d.location,
            description=d.description, sort_order=d.sort_order, is_active=d.is_active,
        ))
    await db.flush()
    stats["departments"] = len(dept_map)

    if dept_map:
        src_majors = (
            await db.execute(select(Major).where(Major.department_id.in_(dept_map.keys())))
        ).scalars().all()
        for m in src_majors:
            db.add(Major(
                department_id=dept_map[m.department_id], name=m.name, code=m.code,
                level=m.level, duration=m.duration, tuition=m.tuition,
                description=m.description, sort_order=m.sort_order, is_active=m.is_active,
            ))
            stats["majors"] += 1
        await db.flush()

    # ---- 宿舍楼 ----
    src_dorms = (
        await db.execute(select(DormBuilding).where(DormBuilding.school_id == source_school_id))
    ).scalars().all()
    for b in src_dorms:
        db.add(DormBuilding(
            school_id=target_school_id, campus_id=target_campus_id, name=b.name, code=b.code,
            gender=b.gender, floors=b.floors, rooms=b.rooms, capacity=b.capacity,
            longitude=b.longitude, latitude=b.latitude,
            checkin_point_id=point_map.get(b.checkin_point_id) if b.checkin_point_id else None,
            description=b.description, sort_order=b.sort_order,
        ))
        stats["dorms"] += 1
    await db.flush()

    # ---- 地图点位 ----
    map_point_map: dict[uuid.UUID, uuid.UUID] = {}
    src_map_points = (
        await db.execute(select(MapPoint).where(MapPoint.school_id == source_school_id))
    ).scalars().all()
    for mp in src_map_points:
        new_id = uuid.uuid4()
        map_point_map[mp.id] = new_id
        db.add(MapPoint(
            id=new_id, school_id=target_school_id, campus_id=target_campus_id, name=mp.name,
            category=mp.category, longitude=mp.longitude, latitude=mp.latitude,
            address=mp.address, icon=mp.icon, color=mp.color, description=mp.description,
            open_time=mp.open_time, phone=mp.phone, images=list(mp.images or []),
            tags=list(mp.tags or []),
            checkin_point_id=point_map.get(mp.checkin_point_id) if mp.checkin_point_id else None,
            is_public=mp.is_public, is_key_point=mp.is_key_point, sort_order=mp.sort_order,
        ))
    await db.flush()
    stats["map_points"] = len(map_point_map)

    # ---- 推荐路线 ----
    src_routes = (
        await db.execute(select(MapRoute).where(MapRoute.school_id == source_school_id))
    ).scalars().all()
    for r in src_routes:
        db.add(MapRoute(
            school_id=target_school_id, campus_id=target_campus_id, name=r.name,
            route_type=r.route_type,
            from_point_id=map_point_map.get(r.from_point_id) if r.from_point_id else None,
            to_point_id=map_point_map.get(r.to_point_id) if r.to_point_id else None,
            waypoints=[dict(w) for w in (r.waypoints or [])],
            polyline=r.polyline, distance_m=r.distance_m, duration_min=r.duration_min,
            description=r.description, steps=list(r.steps or []),
            is_recommended=r.is_recommended, is_active=r.is_active, sort_order=r.sort_order,
        ))
        stats["map_routes"] += 1
    await db.flush()

    # ---- 流程模板（草稿态） ----
    src_templates = (
        await db.execute(select(FlowTemplate).where(FlowTemplate.school_id == source_school_id))
    ).scalars().all()
    for tpl in src_templates:
        # 同校区同 code 已有版本时顺延版本号，避免 (campus, code, version) 唯一约束冲突
        max_version = (
            await db.execute(
                select(func.max(FlowTemplate.version)).where(
                    FlowTemplate.campus_id == target_campus_id,
                    FlowTemplate.code == tpl.code,
                )
            )
        ).scalar_one()
        new_tpl = FlowTemplate(
            school_id=target_school_id, campus_id=target_campus_id, name=tpl.name,
            code=tpl.code, version=int(max_version or 0) + 1, status="draft",
            description=tpl.description, audience=tpl.audience, is_active=False,
        )
        db.add(new_tpl)
        await db.flush()
        stats["flow_templates"] += 1

        src_nodes = (
            await db.execute(
                select(FlowNode).where(FlowNode.template_id == tpl.id).order_by(FlowNode.order_no)
            )
        ).scalars().all()
        node_map: dict[uuid.UUID, uuid.UUID] = {}
        for n in src_nodes:
            new_node_id = uuid.uuid4()
            node_map[n.id] = new_node_id
            db.add(FlowNode(
                id=new_node_id, template_id=new_tpl.id, code=n.code, name=n.name,
                order_no=n.order_no, node_type=n.node_type, description=n.description,
                icon=n.icon, is_required=n.is_required,
                form_fields=list(n.form_fields or []),
                required_materials=list(n.required_materials or []),
                need_verify=n.need_verify, verifier_role=n.verifier_role,
                checkin_point_id=point_map.get(n.checkin_point_id) if n.checkin_point_id else None,
                estimated_minutes=n.estimated_minutes, config=dict(n.config or {}),
            ))
            stats["flow_nodes"] += 1
        await db.flush()

        if node_map:
            src_deps = (
                await db.execute(
                    select(FlowNodeDependency).where(
                        FlowNodeDependency.node_id.in_(node_map.keys())
                    )
                )
            ).scalars().all()
            for dep in src_deps:
                target_dep = node_map.get(dep.depends_on_node_id)
                if target_dep is None:
                    continue
                db.add(FlowNodeDependency(
                    node_id=node_map[dep.node_id], depends_on_node_id=target_dep,
                ))
            await db.flush()

    # ---- FAQ ----
    src_faqs = (
        await db.execute(select(Faq).where(Faq.school_id == source_school_id))
    ).scalars().all()
    for f in src_faqs:
        db.add(Faq(
            school_id=target_school_id, campus_id=target_campus_id, question=f.question,
            answer=f.answer, category=f.category, keywords=f.keywords,
            sort_order=f.sort_order, is_active=f.is_active, is_hot=f.is_hot,
        ))
        stats["faqs"] += 1

    # ---- 公告（统一转草稿，避免误发布） ----
    src_notices = (
        await db.execute(select(Notice).where(Notice.school_id == source_school_id))
    ).scalars().all()
    for notice in src_notices:
        db.add(Notice(
            school_id=target_school_id, campus_id=target_campus_id, title=notice.title,
            summary=notice.summary, content=notice.content, notice_type=notice.notice_type,
            audience=notice.audience, is_top=False, status="draft",
            author_name=notice.author_name,
        ))
        stats["notices"] += 1

    # ---- 系统参数（跳过密钥） ----
    src_configs = (
        await db.execute(select(SystemConfig).where(SystemConfig.school_id == source_school_id))
    ).scalars().all()
    for c in src_configs:
        key = (c.config_key or "").lower()
        if c.is_secret or any(h in key for h in SECRET_HINTS):
            continue
        db.add(SystemConfig(
            school_id=target_school_id, campus_id=target_campus_id,
            config_key=c.config_key, config_value=c.config_value,
            group_name=c.group_name, description=c.description, is_secret=False,
        ))
        stats["configs"] += 1

    await db.flush()
    logger.info("配置克隆完成 src=%s dst=%s stats=%s", source_school_id, target_school_id, stats)
    return stats
