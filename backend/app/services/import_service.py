"""新生名单批量导入（Excel / CSV）：预检、导入与批次撤销。"""

from __future__ import annotations

import asyncio
import csv
import io
import re
import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import encrypt_field, hash_password, mask_id_card
from app.models import (
    Department,
    DormBuilding,
    Major,
    Material,
    Student,
    StudentFlowProgress,
)

logger = get_logger(__name__)

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "student_no": ("学号", "考生号", "student_no", "编号"),
    "name": ("姓名", "name"),
    "gender": ("性别", "gender"),
    "id_card": ("身份证号", "身份证", "证件号", "id_card"),
    "phone": ("手机号", "联系电话", "电话", "phone"),
    "department": ("院系", "学院", "department"),
    "major": ("专业", "major"),
    "class_name": ("班级", "class_name"),
    "dorm": ("宿舍楼", "宿舍", "dorm"),
    "room_no": ("房间号", "宿舍号", "room_no"),
    "bed_no": ("床位号", "床位", "bed_no"),
    "hometown": ("生源地", "籍贯", "hometown"),
    "email": ("邮箱", "email"),
}

REQUIRED_COLUMNS = ("student_no", "name")
ID_CARD_PATTERN = re.compile(r"^\d{15}$|^\d{17}[\dXx]$")
MAX_RETURN_ERRORS = 200


def _normalize_header(header: str) -> str:
    h = (header or "").strip().lower().replace(" ", "")
    for key, aliases in COLUMN_ALIASES.items():
        if h in (a.lower() for a in aliases):
            return key
    return h


def _read_rows(filename: str, blob: bytes) -> list[dict[str, Any]]:
    lower = filename.lower()
    raw_rows: list[list[str]] = []
    if lower.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "gbk"):
            try:
                text = blob.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise RuntimeError("CSV 编码无法识别，请另存为 UTF-8")
        raw_rows = [row for row in csv.reader(io.StringIO(text)) if any(c.strip() for c in row)]
    else:
        from openpyxl import load_workbook

        wb = load_workbook(filename=io.BytesIO(blob), read_only=True, data_only=True)
        sheet = wb.worksheets[0]
        for row in sheet.iter_rows(values_only=True):
            values = ["" if v is None else str(v).strip() for v in row]
            if any(values):
                raw_rows.append(values)
        wb.close()

    if not raw_rows:
        raise RuntimeError("文件中没有数据")
    headers = [_normalize_header(h) for h in raw_rows[0]]
    rows: list[dict[str, Any]] = []
    for line_no, values in enumerate(raw_rows[1:], start=2):
        item: dict[str, Any] = {"_row": line_no}
        for idx, header in enumerate(headers):
            if not header:
                continue
            item[header] = values[idx].strip() if idx < len(values) else ""
        if item.get("student_no") or item.get("name"):
            rows.append(item)
    return rows


async def _load_lookups(
    db: AsyncSession, school_id: uuid.UUID, campus_id: uuid.UUID
) -> dict[str, Any]:
    depts = {
        d.name: d.id
        for d in (
            await db.execute(
                select(Department).where(
                    Department.school_id == school_id, Department.campus_id == campus_id
                )
            )
        ).scalars().all()
    }
    # 专业必须限定在本校区，且用（院系, 专业）作为键，避免多校区/多院系同名专业错配
    majors: dict[tuple[str, str], uuid.UUID] = {}
    major_by_name: dict[str, list[uuid.UUID]] = {}
    for major, dept_name in (
        await db.execute(
            select(Major, Department.name)
            .join(Department, Department.id == Major.department_id)
            .where(Department.school_id == school_id, Department.campus_id == campus_id)
        )
    ).all():
        majors[(dept_name, major.name)] = major.id
        major_by_name.setdefault(major.name, []).append(major.id)
    dorms = {
        b.name: b.id
        for b in (
            await db.execute(
                select(DormBuilding).where(
                    DormBuilding.school_id == school_id, DormBuilding.campus_id == campus_id
                )
            )
        ).scalars().all()
    }
    return {
        "departments": depts,
        "majors": majors,
        "major_by_name": major_by_name,
        "dorms": dorms,
    }


def _resolve_major(
    lookups: dict[str, Any], department_name: str, major_name: str
) -> tuple[uuid.UUID | None, str]:
    if not major_name:
        return None, ""
    if department_name:
        major_id = lookups["majors"].get((department_name, major_name))
        if major_id is None:
            return None, f"专业“{major_name}”不属于院系“{department_name}”，请检查填写"
        return major_id, ""
    candidates = lookups["major_by_name"].get(major_name, [])
    if not candidates:
        return None, f"专业“{major_name}”不存在，请先在组织架构中创建"
    if len(set(candidates)) > 1:
        return None, f"专业“{major_name}”在本校区有重名，请同时填写院系"
    return candidates[0], ""


def _build_row(
    row: dict[str, Any], lookups: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """校验单行，返回 (可写入的字段, 错误消息)。"""
    student_no = str(row.get("student_no", "")).strip()
    name = str(row.get("name", "")).strip()
    if not student_no or not name:
        return None, "学号或姓名为空"

    department_name = str(row.get("department", "")).strip()
    major_name = str(row.get("major", "")).strip()
    dorm_name = str(row.get("dorm", "")).strip()
    if department_name and department_name not in lookups["departments"]:
        return None, f"院系“{department_name}”不存在，请先在组织架构中创建"
    major_id, major_problem = _resolve_major(lookups, department_name, major_name)
    if major_problem:
        return None, major_problem
    if dorm_name and dorm_name not in lookups["dorms"]:
        return None, f"宿舍楼“{dorm_name}”不存在，请先在组织架构中创建"

    id_card = str(row.get("id_card", "")).strip()
    if id_card and not ID_CARD_PATTERN.match(id_card):
        return None, "身份证号应为 15 位或 18 位，请检查是否填错列"

    payload = {
        "name": name,
        "gender": str(row.get("gender", "")).strip(),
        "phone": str(row.get("phone", "")).strip(),
        "email": str(row.get("email", "")).strip(),
        "class_name": str(row.get("class_name", "")).strip(),
        "room_no": str(row.get("room_no", "")).strip(),
        "bed_no": str(row.get("bed_no", "")).strip(),
        "hometown": str(row.get("hometown", "")).strip(),
        "department_id": lookups["departments"].get(department_name),
        "major_id": major_id,
        "dorm_building_id": lookups["dorms"].get(dorm_name),
    }
    return payload, ""


async def preview_students(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    campus_id: uuid.UUID,
    filename: str,
    blob: bytes,
    limit: int = MAX_RETURN_ERRORS,
) -> dict[str, Any]:
    """只读预检：不写库，提前告诉管理员会新增/更新多少、哪些行有问题。"""
    rows = _read_rows(filename, blob)
    if not rows:
        raise RuntimeError("未解析到有效数据行")
    missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        raise RuntimeError("缺少必填列：" + "、".join(COLUMN_ALIASES[c][0] for c in missing))

    lookups = await _load_lookups(db, school_id, campus_id)
    existing = {
        str(no)
        for no in (
            await db.execute(
                select(Student.student_no).where(
                    Student.school_id == school_id, Student.deleted_at.is_(None)
                )
            )
        ).scalars().all()
    }
    deleted = {
        str(no)
        for no in (
            await db.execute(
                select(Student.student_no).where(
                    Student.school_id == school_id, Student.deleted_at.is_not(None)
                )
            )
        ).scalars().all()
    }

    created = updated = 0
    errors: list[dict[str, Any]] = []
    for row in rows:
        student_no = str(row.get("student_no", "")).strip()
        payload, problem = _build_row(row, lookups)
        if payload is None:
            errors.append({"row": row["_row"], "student_no": student_no, "message": problem})
            continue
        if student_no in deleted:
            errors.append(
                {
                    "row": row["_row"],
                    "student_no": student_no,
                    "message": "该学号存在于回收站，请先恢复或彻底删除后再导入",
                }
            )
        elif student_no in existing:
            updated += 1
        else:
            created += 1

    return {
        "total": len(rows),
        "created": created,
        "updated": updated,
        "failed": len(errors),
        "errors": errors[:limit] if limit else errors,
        "batch_id": "",
    }


async def import_students(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    campus_id: uuid.UUID,
    filename: str,
    blob: bytes,
    template_id: uuid.UUID | None = None,
    batch_id: str = "",
) -> dict[str, Any]:
    rows = _read_rows(filename, blob)
    if not rows:
        raise RuntimeError("未解析到有效数据行")
    missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        raise RuntimeError("缺少必填列：" + "、".join(COLUMN_ALIASES[c][0] for c in missing))

    lookups = await _load_lookups(db, school_id, campus_id)

    created = updated = failed = 0
    errors: list[dict[str, Any]] = []

    for row in rows:
        student_no = str(row.get("student_no", "")).strip()
        payload, problem = _build_row(row, lookups)
        if payload is None:
            failed += 1
            errors.append({"row": row["_row"], "student_no": student_no, "message": problem})
            continue

        existing = (
            await db.execute(
                select(Student).where(
                    Student.school_id == school_id,
                    Student.student_no == student_no,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            removed = (
                await db.execute(
                    select(Student.id).where(
                        Student.school_id == school_id,
                        Student.student_no == student_no,
                        Student.deleted_at.is_not(None),
                    )
                )
            ).first()
            if removed is not None:
                failed += 1
                errors.append(
                    {
                        "row": row["_row"],
                        "student_no": student_no,
                        "message": "该学号存在于回收站，请先恢复或彻底删除后再导入",
                    }
                )
                continue
        id_card = str(row.get("id_card", "")).strip()

        # 每行一个 savepoint：单行失败只回滚该行，不会把整批事务打成 aborted
        savepoint = await db.begin_nested()
        try:
            if existing:
                for k, v in payload.items():
                    if v:
                        setattr(existing, k, v)
                if id_card:
                    existing.id_card_encrypted = encrypt_field(id_card)
                    existing.id_card_mask = mask_id_card(id_card)
                # 带模板导入时同步绑定，避免进度行与 student.template_id 不一致
                if template_id:
                    existing.template_id = template_id
                updated += 1
                target = existing
            else:
                target = Student(
                    school_id=school_id,
                    campus_id=campus_id,
                    student_no=student_no,
                    template_id=template_id,
                    password_hash=await asyncio.to_thread(
                        hash_password, student_no[-6:] + "Qm"
                    ),
                    must_change_password=True,
                    id_card_encrypted=encrypt_field(id_card) if id_card else "",
                    id_card_mask=mask_id_card(id_card) if id_card else "",
                    import_batch_id=batch_id,
                    **payload,
                )
                db.add(target)
                created += 1
            await db.flush()

            if template_id:
                from app.models import FlowNode

                nodes = (
                    await db.execute(select(FlowNode).where(FlowNode.template_id == template_id))
                ).scalars().all()
                existing_nodes = {
                    p.node_id
                    for p in (
                        await db.execute(
                            select(StudentFlowProgress).where(
                                StudentFlowProgress.student_id == target.id
                            )
                        )
                    ).scalars().all()
                }
                for node in nodes:
                    if node.id not in existing_nodes:
                        db.add(
                            StudentFlowProgress(
                                student_id=target.id, template_id=template_id,
                                node_id=node.id, status="pending",
                            )
                        )
            await savepoint.commit()
        except Exception as exc:
            await savepoint.rollback()
            logger.warning("导入第 %s 行失败: %s", row.get("_row"), exc)
            failed += 1
            # 不回显底层异常：SQL 语句/绑定参数里可能带身份证与手机号
            errors.append(
                {
                    "row": row["_row"],
                    "student_no": student_no,
                    "message": "该行数据不合法或与已有记录冲突",
                }
            )

    await db.flush()
    return {
        "total": len(rows), "created": created, "updated": updated,
        "failed": failed, "errors": errors[:MAX_RETURN_ERRORS], "batch_id": batch_id,
    }


async def undo_import_batch(
    db: AsyncSession, *, school_id: uuid.UUID, batch_id: str
) -> dict[str, int]:
    """撤销本次导入新建的新生；已被操作过或非本批次创建的记录会跳过。"""
    students = (
        await db.execute(
            select(Student).where(
                Student.school_id == school_id, Student.import_batch_id == batch_id
            )
        )
    ).scalars().all()

    deleted = skipped = 0
    for student in students:
        material_count = (
            await db.execute(
                select(Material.id).where(Material.student_id == student.id).limit(1)
            )
        ).scalar_one_or_none()
        active_progress = (
            await db.execute(
                select(StudentFlowProgress.id).where(
                    StudentFlowProgress.student_id == student.id,
                    StudentFlowProgress.status.notin_(("pending", "skipped")),
                ).limit(1)
            )
        ).scalar_one_or_none()
        if (
            student.activated_at is not None
            or student.checkin_status != "not_started"
            or material_count is not None
            or active_progress is not None
        ):
            skipped += 1
            continue
        await db.execute(
            delete(StudentFlowProgress).where(StudentFlowProgress.student_id == student.id)
        )
        await db.delete(student)
        deleted += 1

    await db.flush()
    return {"deleted": deleted, "skipped": skipped}
