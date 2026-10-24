"""学校数据包：目录读取与离线校验。

校验器是纯函数（不碰数据库），因此 10 校数据可以在不连库的情况下快速迭代；
`import-schools --dry-run` 只调用这里。
"""

from __future__ import annotations

import csv
import io
import json
import shutil
import zipfile
from pathlib import Path

from app.schemas.flow import FlowNodeIn
from app.schemas.school_pack import (
    PackDepartment,
    PackDorm,
    PackFaq,
    PackFlow,
    PackIssue,
    PackMap,
    PackMeta,
    PackStudent,
    PackValidation,
    SchoolPack,
)
from app.services.flow_service import validate_nodes

# 中国大致经纬度范围：超出基本是地理编码失败
LNG_RANGE = (73.0, 136.0)
LAT_RANGE = (3.0, 54.0)


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig")
    return [row for row in csv.DictReader(io.StringIO(text)) if any(v.strip() for v in row.values())]


def _int(value: str | int | None, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def load_pack(school_dir: Path) -> SchoolPack:
    """读取一所学校目录。缺失的可选文件按空处理，meta.json 必须存在。"""
    meta_path = school_dir / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"{school_dir} 缺少 meta.json")

    meta = PackMeta(**_read_json(meta_path))  # type: ignore[arg-type]

    departments = [
        PackDepartment(
            department=row.get("department", "").strip(),
            major=row.get("major", "").strip(),
            level=row.get("level", "本科").strip() or "本科",
            duration=_int(row.get("duration"), 4),
        )
        for row in _read_csv(school_dir / "departments.csv")
    ]

    dorms = [
        PackDorm(
            building=row.get("building", "").strip(),
            code=row.get("code", "").strip(),
            gender=row.get("gender", "不限").strip() or "不限",
            floors=_int(row.get("floors"), 6),
            rooms_per_floor=_int(row.get("rooms_per_floor"), 6),
            beds_per_room=_int(row.get("beds_per_room"), 4),
        )
        for row in _read_csv(school_dir / "dorms.csv")
    ]

    flow = None
    if (school_dir / "flow.json").exists():
        flow = PackFlow(**_read_json(school_dir / "flow.json"))  # type: ignore[arg-type]

    pack_map = None
    if (school_dir / "map.json").exists():
        pack_map = PackMap(**_read_json(school_dir / "map.json"))  # type: ignore[arg-type]

    faqs = [
        PackFaq(
            question=row.get("question", "").strip(),
            answer=row.get("answer", "").strip(),
            category=row.get("category", "综合").strip() or "综合",
            keywords=row.get("keywords", "").strip(),
            is_hot=str(row.get("is_hot", "")).strip().lower() in ("1", "true", "是", "y"),
        )
        for row in _read_csv(school_dir / "faqs.csv")
    ]

    students = [
        PackStudent(
            student_no=row.get("student_no", "").strip(),
            name=row.get("name", "").strip(),
            gender=row.get("gender", "女").strip() or "女",
            department=row.get("department", "").strip(),
            major=row.get("major", "").strip(),
            class_name=row.get("class_name", "").strip(),
            phone=row.get("phone", "").strip(),
            dorm_building=row.get("dorm_building", "").strip(),
            id_card=row.get("id_card", "").strip(),
        )
        for row in _read_csv(school_dir / "students.csv")
    ]

    guide = ""
    guide_path = school_dir / "guide.md"
    if guide_path.exists():
        guide = guide_path.read_text(encoding="utf-8")

    return SchoolPack(
        meta=meta, departments=departments, dorms=dorms, flow=flow,
        map=pack_map, faqs=faqs, students=students, guide=guide,
        path=str(school_dir),
    )


# ---------------- 压缩包导入 ----------------

PACK_ALLOWED_SUFFIXES = frozenset({".json", ".csv", ".md", ".txt", ".jpg", ".jpeg", ".png", ".webp"})
MAX_PACK_ENTRIES = 500
MAX_PACK_BYTES = 50 * 1024 * 1024


def extract_pack_zip(blob: bytes, dest: Path) -> int:
    """把上传的 zip 安全解压到 ``dest``，返回写入的文件数。

    - 只接受白名单后缀，其余条目直接忽略（不解压可执行文件）
    - 每个条目 resolve 后必须仍在 dest 内，防 zip slip
    - 限制条目数与解压后总大小，防 zip bomb
    """
    if not blob:
        raise ValueError("压缩包为空")
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise ValueError("不是有效的 zip 文件") from exc

    dest_root = dest.resolve()
    entries = [item for item in archive.infolist() if not item.is_dir()]
    if len(entries) > MAX_PACK_ENTRIES:
        raise ValueError(f"压缩包条目过多（{len(entries)} > {MAX_PACK_ENTRIES}）")

    written = 0
    total = 0
    for info in entries:
        name = info.filename.replace("\\", "/")
        if name.startswith("__MACOSX/") or name.endswith(".DS_Store"):
            continue
        if Path(name).suffix.lower() not in PACK_ALLOWED_SUFFIXES:
            continue
        target = (dest_root / name).resolve()
        if not target.is_relative_to(dest_root):
            raise ValueError(f"压缩包包含非法路径：{name}")
        total += info.file_size
        if total > MAX_PACK_BYTES:
            raise ValueError("压缩包解压后超过 50MB 限制")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with archive.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
        except (RuntimeError, OSError) as exc:
            raise ValueError(f"解压 {name} 失败：{exc}") from exc
        written += 1

    if written == 0:
        raise ValueError("压缩包里没有可识别的数据包文件（meta.json / csv / md）")
    return written


def resolve_pack_root(root: Path) -> Path:
    """兼容 zip 里多套一层目录：向下找到直接包含 ``<学校>/meta.json`` 的那一层。"""
    current = root
    for _ in range(4):
        if any((d / "meta.json").exists() for d in current.iterdir() if d.is_dir()):
            return current
        children = [d for d in current.iterdir() if d.is_dir() and not d.name.startswith(".")]
        if len(children) != 1:
            break
        current = children[0]
    return current


def load_all(root: Path, only: list[str] | None = None) -> list[SchoolPack]:
    packs: list[SchoolPack] = []
    wanted = {c.upper() for c in only} if only else None
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if wanted and child.name.upper() not in wanted:
            continue
        packs.append(load_pack(child))
    return packs


def validate_pack(pack: SchoolPack) -> PackValidation:
    """纯函数校验：只判断数据自洽性，不查库。"""
    code = pack.meta.code
    issues: list[PackIssue] = []

    def err(section: str, item: str, message: str) -> None:
        issues.append(PackIssue(level="error", section=section, item=item, message=message))

    def pending(section: str, item: str, message: str) -> None:
        issues.append(PackIssue(level="pending", section=section, item=item, message=message))

    # ---- 校区与坐标 ----
    for campus in pack.meta.campuses:
        if not (LNG_RANGE[0] <= campus.longitude <= LNG_RANGE[1]):
            err("campus", campus.name, f"经度 {campus.longitude} 超出中国范围，疑似地理编码失败")
        if not (LAT_RANGE[0] <= campus.latitude <= LAT_RANGE[1]):
            err("campus", campus.name, f"纬度 {campus.latitude} 超出中国范围，疑似地理编码失败")
        if not campus.address:
            pending("campus", campus.name, "缺少地址，需现场核对")

    if not pack.meta.report_start:
        pending("meta", "report_start", "报到开始日期缺失，需学校确认")

    # ---- 院系与专业 ----
    majors_by_dept: dict[str, set[str]] = {}
    for row in pack.departments:
        if not row.department:
            err("departments", "-", "存在空院系名")
            continue
        majors_by_dept.setdefault(row.department, set())
        if row.major:
            if row.major in majors_by_dept[row.department]:
                err("departments", row.major, f"{row.department} 下专业重复")
            majors_by_dept[row.department].add(row.major)

    if not pack.departments:
        pending("departments", "-", "未提供院系专业，导入后需手工补充")

    # ---- 宿舍 ----
    seen_buildings: set[str] = set()
    for dorm in pack.dorms:
        if dorm.building in seen_buildings:
            err("dorms", dorm.building, "宿舍楼重复")
        seen_buildings.add(dorm.building)

    # ---- 流程 ----
    if pack.flow is None:
        pending("flow", "-", "未提供流程，导入后使用系统模板草稿")
    elif not pack.flow.nodes:
        err("flow", pack.flow.code, "流程没有任何环节")
    else:
        try:
            nodes = [FlowNodeIn(**node) for node in pack.flow.nodes]
        except Exception as exc:  # noqa: BLE001 - pydantic 校验信息需要原样透出
            err("flow", pack.flow.code, f"环节字段不合法：{exc}")
        else:
            result = validate_nodes(nodes)
            for issue in result.errors:
                err("flow", pack.flow.code, issue.message)

    # ---- 地图 ----
    point_names: set[str] = set()
    if pack.map is not None:
        for point in pack.map.points:
            if point.name in point_names:
                err("map", point.name, "点位名称重复")
            point_names.add(point.name)
            if not (LNG_RANGE[0] <= point.longitude <= LNG_RANGE[1]) or not (
                LAT_RANGE[0] <= point.latitude <= LAT_RANGE[1]
            ):
                err("map", point.name, "点位坐标超出中国范围")
        for route in pack.map.routes:
            if route.from_point not in point_names:
                err("map", route.name, f"起点 {route.from_point} 不在点位列表中")
            if route.to_point not in point_names:
                err("map", route.name, f"终点 {route.to_point} 不在点位列表中")

    # ---- FAQ ----
    seen_questions: set[str] = set()
    for faq in pack.faqs:
        if faq.question in seen_questions:
            err("faqs", faq.question[:20], "问题重复")
        seen_questions.add(faq.question)
        if not faq.answer:
            pending("faqs", faq.question[:20], "答案为空")

    # ---- 新生 ----
    seen_nos: set[str] = set()
    dept_names = set(majors_by_dept)
    for student in pack.students:
        if student.student_no in seen_nos:
            err("students", student.student_no, "包内学号重复")
        seen_nos.add(student.student_no)
        if student.department and student.department not in dept_names:
            err("students", student.student_no, f"院系 {student.department} 未在 departments.csv 中声明")
        declared_majors = majors_by_dept.get(student.department) if student.department else None
        if student.major and declared_majors and student.major not in declared_majors:
            err("students", student.student_no, f"专业 {student.major} 不属于 {student.department}")
        if student.dorm_building and student.dorm_building not in seen_buildings:
            err("students", student.student_no, f"宿舍楼 {student.dorm_building} 未在 dorms.csv 中声明")

    if pack.students:
        pending("students", "-", "名单为演示数据（构造姓名/手机号），正式上线需替换为真实名单")

    stats = {
        "campuses": len(pack.meta.campuses),
        "departments": len(majors_by_dept),
        "majors": sum(len(v) for v in majors_by_dept.values()),
        "dorms": len(pack.dorms),
        "flow_nodes": len(pack.flow.nodes) if pack.flow else 0,
        "map_points": len(pack.map.points) if pack.map else 0,
        "map_routes": len(pack.map.routes) if pack.map else 0,
        "faqs": len(pack.faqs),
        "students": len(pack.students),
        "guide_chars": len(pack.guide),
    }

    return PackValidation(
        code=code, ok=not any(i.level == "error" for i in issues),
        issues=issues, stats=stats,
    )
