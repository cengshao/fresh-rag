"""新生名单批量导入（Excel / CSV）。"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_field, hash_password, mask_id_card
from app.models import Department, DormBuilding, Major, Student, StudentFlowProgress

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


async def import_students(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    campus_id: uuid.UUID,
    filename: str,
    blob: bytes,
    template_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    rows = _read_rows(filename, blob)
    if not rows:
        raise RuntimeError("未解析到有效数据行")
    missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        raise RuntimeError("缺少必填列：" + "、".join(COLUMN_ALIASES[c][0] for c in missing))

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
    majors = {
        m.name: m.id
        for m in (
            await db.execute(
                select(Major)
                .join(Department, Department.id == Major.department_id)
                .where(Department.school_id == school_id)
            )
        ).scalars().all()
    }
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

    created = updated = failed = 0
    errors: list[dict[str, Any]] = []

    for row in rows:
        student_no = str(row.get("student_no", "")).strip()
        name = str(row.get("name", "")).strip()
        if not student_no or not name:
            failed += 1
            errors.append({"row": row["_row"], "student_no": student_no, "message": "学号或姓名为空"})
            continue

        existing = (
            await db.execute(
                select(Student).where(
                    Student.school_id == school_id, Student.student_no == student_no
                )
            )
        ).scalar_one_or_none()
        payload = {
            "name": name,
            "gender": str(row.get("gender", "")).strip(),
            "phone": str(row.get("phone", "")).strip(),
            "email": str(row.get("email", "")).strip(),
            "class_name": str(row.get("class_name", "")).strip(),
            "room_no": str(row.get("room_no", "")).strip(),
            "bed_no": str(row.get("bed_no", "")).strip(),
            "hometown": str(row.get("hometown", "")).strip(),
            "department_id": depts.get(str(row.get("department", "")).strip()),
            "major_id": majors.get(str(row.get("major", "")).strip()),
            "dorm_building_id": dorms.get(str(row.get("dorm", "")).strip()),
        }
        id_card = str(row.get("id_card", "")).strip()

        try:
            if existing:
                for k, v in payload.items():
                    if v:
                        setattr(existing, k, v)
                if id_card:
                    existing.id_card_encrypted = encrypt_field(id_card)
                    existing.id_card_mask = mask_id_card(id_card)
                updated += 1
                target = existing
            else:
                target = Student(
                    school_id=school_id,
                    campus_id=campus_id,
                    student_no=student_no,
                    template_id=template_id,
                    password_hash=hash_password(student_no[-6:] + "Qm"),
                    must_change_password=True,
                    id_card_encrypted=encrypt_field(id_card) if id_card else "",
                    id_card_mask=mask_id_card(id_card) if id_card else "",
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
        except Exception as exc:
            failed += 1
            errors.append({"row": row["_row"], "student_no": student_no, "message": str(exc)[:200]})

    await db.flush()
    return {
        "total": len(rows), "created": created, "updated": updated,
        "failed": failed, "errors": errors[:50],
    }
