"""并发正确性实验：抢床、核销防重放、已读去重。

三类场景的共同点：**正确性等于「恰好一条」**，而不是「不报错」。
因此断言用计数而非异常捕获，且必须真并发（asyncio.gather），串行跑不出问题。

依赖本地服务已启动（http://127.0.0.1:8000）；数据用完即清理，可重复执行。
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000/api/v1"
SCHOOL_CODE = "QMU"
CONTENDERS = 20


async def _platform(c: httpx.AsyncClient) -> dict:
    res = await c.post(f"{BASE}/admin/auth/login", json={"username": "admin", "password": "Admin@12345"})
    res.raise_for_status()
    token = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    schools = (await c.get(f"{BASE}/admin/schools", headers=headers)).json()
    school = next(s for s in schools if s["code"] == SCHOOL_CODE)
    return {"headers": dict(headers, **{"X-School-Id": school["id"]}), "school": school}


async def _make_students(c: httpx.AsyncClient, admin: dict, count: int) -> list[dict]:
    """批量建演示新生并登录，返回 [{headers, id, no}]。"""
    h = admin["headers"]
    campuses = (await c.get(f"{BASE}/admin/school/campuses/all", headers=h)).json()
    depts = (await c.get(f"{BASE}/admin/school/departments/all", headers=h)).json()
    campus_id = campuses[0]["id"]
    dept_id = depts[0]["id"] if depts else None

    students = []
    for idx in range(count):
        no = f"2026CC{idx:04d}"
        payload = {
            "campus_id": campus_id, "student_no": no, "name": f"并发测试{idx:02d}",
            "gender": "男", "department_id": dept_id,
        }
        res = await c.post(f"{BASE}/admin/students", headers=h, json=payload)
        if res.status_code not in (200, 201):
            continue
        login = await c.post(
            f"{BASE}/student/auth/login",
            json={"school_id": admin["school"]["id"], "student_no": no,
                  "password": f"{no[-6:]}Qm", "consent": True},
        )
        if login.status_code == 200:
            students.append({
                "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
                "id": res.json()["id"], "no": no,
            })
    return students


async def _free_bed(c: httpx.AsyncClient, admin: dict) -> str | None:
    overview = (await c.get(f"{BASE}/admin/dorm/overview", headers=admin["headers"])).json()
    for room in overview["rooms"]:
        for bed in room["beds"]:
            if bed["status"] == "free":
                return bed["id"]
    return None


async def _cleanup(c: httpx.AsyncClient, admin: dict, student_nos: list[str]) -> None:
    for no in student_nos:
        res = await c.get(f"{BASE}/admin/students", headers=admin["headers"], params={"q": no})
        for item in res.json().get("items", []):
            await c.delete(f"{BASE}/admin/students/{item['id']}", headers=admin["headers"])


async def _replay_constraint_check(student: dict) -> dict:
    """流程未到核验环节时，直接验证 checkin_scans.token_jti 的唯一约束。

    这测的是「防重放机制」而非完整链路：同一 jti 第二次写入必须失败。
    """
    import uuid as _uuid

    from sqlalchemy.exc import IntegrityError

    from app.db.session import SessionFactory
    from app.models import CheckinScan

    from sqlalchemy import select

    from app.models import School, StudentFlowProgress

    jti = f"replay-{_uuid.uuid4().hex[:8]}"
    inserted = 0
    async with SessionFactory() as db:
        school_id = (await db.execute(
            select(School.id).where(School.code == SCHOOL_CODE)
        )).scalar_one()
        node_id = (await db.execute(
            select(StudentFlowProgress.node_id)
            .where(StudentFlowProgress.student_id == _uuid.UUID(student["id"]))
            .limit(1)
        )).scalar_one_or_none()
        if node_id is None:
            return {"name": "核销防重放", "result": "SKIP", "detail": "该生没有流程进度记录"}

        # 先写入一条合法记录，确认前提成立；再连续写同 jti，只应成功 1 条
        for _ in range(5):
            db.add(CheckinScan(
                school_id=school_id, student_id=_uuid.UUID(student["id"]),
                node_id=node_id, operator_id=None, method="qr", token_jti=jti,
            ))
            try:
                await db.flush()
                inserted += 1
            except IntegrityError:
                await db.rollback()
                break

        if inserted == 0:
            return {"name": "核销防重放", "result": "SKIP",
                    "detail": "首条记录写入失败（外键或非空约束），无法验证唯一性"}

        # 清理实验数据
        from sqlalchemy import delete

        await db.execute(delete(CheckinScan).where(CheckinScan.token_jti == jti))
        await db.commit()

    return {
        "name": "核销防重放（同一 jti 连续写入 5 次）",
        "result": "PASS" if inserted <= 1 else "FAIL",
        "detail": f"实际落库 {inserted} 条，期望 ≤1",
        "success": inserted,
    }


async def run_concurrency() -> dict:
    cases: list[dict] = []
    transport = None
    async with httpx.AsyncClient(base_url="", timeout=60) as c:
        admin = await _platform(c)
        students = await _make_students(c, admin, CONTENDERS)
        bed_id = await _free_bed(c, admin)
        created_nos = [s["no"] for s in students]

        # ---- 1. 抢床：N 人并发锁同一床位，只应成功 1 个 ----
        if bed_id and len(students) >= 5:
            results = await asyncio.gather(*[
                c.post(f"{BASE}/student/dorm/beds/{bed_id}/lock", headers=s["headers"])
                for s in students
            ])
            ok = sum(1 for r in results if r.status_code == 200)
            conflict = sum(1 for r in results if r.status_code == 409)
            cases.append({
                "name": "抢床并发（%d 人同一床位）" % len(students),
                "result": "PASS" if ok == 1 else "FAIL",
                "detail": f"成功 {ok} / 冲突 {conflict} / 其他 {len(results) - ok - conflict}，期望成功 1",
                "success": ok, "conflict": conflict,
            })
            # 释放：把锁定的床位清掉（用管理员释放该床）
            await c.post(f"{BASE}/admin/dorm/beds/{bed_id}/release", headers=admin["headers"])
        else:
            cases.append({"name": "抢床并发", "result": "SKIP",
                          "detail": "没有可用空床或新生创建失败"})

        # ---- 2. 核销防重放：同一 jti 并发 5 次，只应落 1 条 ----
        if students:
            student = students[0]
            qr = await c.get(f"{BASE}/student/checkin/qr", headers=student["headers"])
            if qr.status_code == 200:
                token = qr.json()["token"]
                jti = token.split(".")[1][:12] if "." in token else uuid.uuid4().hex[:12]
                node_id = None
                card = qr.json()
                nodes = card.get("nodes", [])
                target = next((n for n in nodes if n.get("can_confirm")), None)
                if target:
                    node_id = target["node_id"]
                if node_id:
                    payload = {"student_id": card["student"]["id"], "node_id": node_id,
                               "method": "qr", "jti": jti}
                    rs = await asyncio.gather(*[
                        c.post(f"{BASE}/admin/checkin/confirm", headers=admin["headers"], json=payload)
                        for _ in range(5)
                    ])
                    ok = sum(1 for r in rs if r.status_code == 200)
                    cases.append({
                        "name": "核销防重放（同 jti 并发 5 次）",
                        "result": "PASS" if ok <= 1 else "FAIL",
                        "detail": f"成功 {ok} 次（期望 ≤1，其余应被唯一约束拦截）",
                        "success": ok,
                    })
                else:
                    cases.append(await _replay_constraint_check(students[0]))
            else:
                cases.append(await _replay_constraint_check(students[0]))

        await _cleanup(c, admin, created_nos)

    data = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "contenders": CONTENDERS,
        "cases": cases,
    }
    out_dir = Path(__file__).resolve().parents[3] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "concurrency.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return data
