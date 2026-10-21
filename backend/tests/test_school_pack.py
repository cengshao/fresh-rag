"""数据包读取与校验器测试（纯函数，不连库）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.school_pack import load_pack, validate_pack


def _write(dir_path: Path, name: str, content: str) -> None:
    (dir_path / name).write_text(content, encoding="utf-8")


def _base_meta(**overrides) -> dict:
    meta = {
        "name": "测试学院", "code": "TST", "short_name": "测院",
        "city": "测试市", "province": "测试省", "address": "测试路 1 号",
        "report_start": "2026-09-05", "report_end": "2026-09-07",
        "campuses": [{"name": "主校区", "address": "测试路 1 号",
                      "longitude": 118.6, "latitude": 24.8}],
    }
    meta.update(overrides)
    return meta


def _build(tmp_path: Path, *, meta: dict | None = None, students: str | None = None) -> Path:
    folder = tmp_path / "tst"
    folder.mkdir(parents=True)
    _write(folder, "meta.json", json.dumps(meta or _base_meta(), ensure_ascii=False))
    _write(
        folder, "departments.csv",
        "department,major,level,duration\n文学院,汉语言文学,本科,4\n",
    )
    _write(
        folder, "students.csv",
        students or "student_no,name,gender,department,major,class_name,phone,dorm_building\n"
        "2026900001,陈知遥,女,文学院,汉语言文学,汉语2601,13800000001,\n",
    )
    return folder


def test_valid_pack_passes(tmp_path: Path):
    pack = load_pack(_build(tmp_path))
    result = validate_pack(pack)
    assert result.ok, [i.message for i in result.errors]
    assert result.stats["departments"] == 1
    assert result.stats["majors"] == 1


def test_missing_meta_raises(tmp_path: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        load_pack(empty)


def test_student_with_unknown_department_rejected(tmp_path: Path):
    folder = _build(
        tmp_path,
        students="student_no,name,gender,department,major,class_name,phone,dorm_building\n"
        "2026900002,林未晞,女,不存在学院,某专业,某班,13800000002,\n",
    )
    result = validate_pack(load_pack(folder))
    assert not result.ok
    assert any("未在 departments.csv" in i.message for i in result.errors)


def test_duplicate_student_no_rejected(tmp_path: Path):
    folder = _build(
        tmp_path,
        students="student_no,name,gender,department,major,class_name,phone,dorm_building\n"
        "2026900003,甲,女,文学院,汉语言文学,一班,13800000003,\n"
        "2026900003,乙,女,文学院,汉语言文学,一班,13800000004,\n",
    )
    result = validate_pack(load_pack(folder))
    assert not result.ok
    assert any("学号重复" in i.message for i in result.errors)


def test_coordinate_out_of_china_rejected(tmp_path: Path):
    meta = _base_meta(campuses=[{"name": "主校区", "longitude": 10.0, "latitude": 24.8}])
    result = validate_pack(load_pack(_build(tmp_path, meta=meta)))
    assert not result.ok
    assert any("经度" in i.message for i in result.errors)


def test_flow_cycle_rejected(tmp_path: Path):
    folder = _build(tmp_path)
    _write(folder, "flow.json", json.dumps({
        "name": "流程", "code": "freshman", "nodes": [
            {"code": "a", "name": "A", "order_no": 1, "depends_on": ["b"]},
            {"code": "b", "name": "B", "order_no": 2, "depends_on": ["a"]},
        ],
    }, ensure_ascii=False))
    result = validate_pack(load_pack(folder))
    assert not result.ok
    assert any("环路" in i.message for i in result.errors)


def test_map_route_with_unknown_point_rejected(tmp_path: Path):
    folder = _build(tmp_path)
    _write(folder, "map.json", json.dumps({
        "points": [{"name": "东门", "longitude": 118.6, "latitude": 24.8}],
        "routes": [{"name": "东门 → 大厅", "from_point": "东门", "to_point": "大厅"}],
    }, ensure_ascii=False))
    result = validate_pack(load_pack(folder))
    assert not result.ok
    assert any("终点" in i.message for i in result.errors)


def test_pending_flags_do_not_block(tmp_path: Path):
    folder = _build(tmp_path)
    result = validate_pack(load_pack(folder))
    assert result.ok
    # 演示新生与缺失热线属于「待确认」，不算错误
    assert any(i.level == "pending" for i in result.issues)
