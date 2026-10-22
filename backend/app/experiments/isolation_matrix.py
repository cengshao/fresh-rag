"""越权测试矩阵：资源 × 操作 × 角色，逐格断言。

不手写预期结果，而是按规则自动生成组合：
- 本校管理员访问本校资源 → 必须 200
- 本校管理员把 X-School-Id 换成他校 → 必须 404
- 平台超管不带学校头访问租户接口 → 必须 400 SCHOOL_REQUIRED
- 他校管理员读取本校资源 id → 必须 404

矩阵跑在真实 ASGI 应用上（不需要起服务），因此可作为论文「安全性验证」的可复现证据。
"""

from __future__ import annotations

import json
from datetime import datetime

import httpx

from app.core.logging import get_logger
from app.main import app

logger = get_logger(__name__)

BASE = "http://test/api/v1"

# 只读资源端点：越权最容易出问题，且不产生副作用
RESOURCES = [
    ("campus", "校区", "/admin/school/campuses/all"),
    ("department", "院系", "/admin/school/departments/all"),
    ("dorm", "宿舍楼", "/admin/school/dorms/all"),
    ("map_point", "地图点位", "/admin/map/points/all"),
    ("flow", "流程模板", "/admin/flow/templates"),
    ("faq", "常见问题", "/admin/notice/faqs/all"),
    ("student", "新生", "/admin/students"),
    ("dashboard", "仪表盘", "/admin/system/dashboard"),
]


async def _login(c: httpx.AsyncClient, username: str, password: str) -> str | None:
    res = await c.post(f"{BASE}/admin/auth/login", json={"username": username, "password": password})
    if res.status_code != 200:
        logger.warning("矩阵登录失败 user=%s status=%s", username, res.status_code)
        return None
    return res.json().get("access_token")


async def _schools(c: httpx.AsyncClient, token: str) -> list[dict]:
    res = await c.get(f"{BASE}/admin/schools", headers={"Authorization": f"Bearer {token}"})
    if res.status_code != 200:
        return []
    return res.json()


def _row(role: str, method: str, path: str, expected: int, actual: int, note: str = "") -> dict:
    ok = actual == expected
    return {
        "role": role, "method": method, "path": path,
        "expected": expected, "actual": actual,
        "result": "PASS" if ok else "FAIL", "note": note,
    }


async def run_matrix() -> dict:
    transport = httpx.ASGITransport(app=app)
    rows: list[dict] = []
    missing: list[str] = []

    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as c:
        platform = await _login(c, "admin", "Admin@12345")
        if platform is None:
            raise RuntimeError("平台超管登录失败，请先执行 seed-demo")

        schools = await _schools(c, platform)
        if len(schools) < 2:
            raise RuntimeError("至少需要两所学校才能做越权矩阵")

        # A 校必须是有管理员的学校（qmu_admin），B 校取另一所启用学校；
        # 评测语料库（EVAL，archived）没有管理员，不能作为被观测对象。
        by_code = {s["code"]: s for s in schools}
        a = by_code.get("QMU") or schools[0]
        b = next(
            (s for s in schools if s["id"] != a["id"] and s.get("status") == "active"),
            schools[1],
        )

        token_a = await _login(c, "qmu_admin", "School@12345")
        token_b = None
        for user, pwd in (("yttc_admin", "Yttc@12345"), ("ljut_admin", "School@12345")):
            token_b = await _login(c, user, pwd)
            if token_b:
                break

        # 1) 本校访问：应 200
        if token_a:
            for key, label, path in RESOURCES:
                res = await c.get(
                    f"{BASE}{path}",
                    headers={"Authorization": f"Bearer {token_a}", "X-School-Id": a["id"]},
                )
                rows.append(_row(f"本校管理员({a['code']})", "GET", path, 200, res.status_code, label))
        else:
            missing.append("本校管理员账号 qmu_admin 不可用")

        # 2) 换学校头：越权应 404
        if token_a:
            for key, label, path in RESOURCES:
                res = await c.get(
                    f"{BASE}{path}",
                    headers={"Authorization": f"Bearer {token_a}", "X-School-Id": b["id"]},
                )
                rows.append(_row(f"跨校注入({b['code']})", "GET", path, 404, res.status_code, label))

        # 3) 平台超管缺学校头：应 400
        for key, label, path in RESOURCES:
            res = await c.get(f"{BASE}{path}", headers={"Authorization": f"Bearer {platform}"})
            rows.append(_row("平台超管-缺学校头", "GET", path, 400, res.status_code, label))

        # 4) 平台超管指定学校：应 200
        for key, label, path in RESOURCES:
            res = await c.get(
                f"{BASE}{path}",
                headers={"Authorization": f"Bearer {platform}", "X-School-Id": a["id"]},
            )
            rows.append(_row("平台超管-指定学校", "GET", path, 200, res.status_code, label))

        # 5) B 校管理员改 URL id 读 A 校新生详情：应 404
        if token_b:
            res = await c.get(
                f"{BASE}/admin/students",
                headers={"Authorization": f"Bearer {token_b}", "X-School-Id": b["id"]},
            )
            items = res.json().get("items", []) if res.status_code == 200 else []
            a_students = await c.get(
                f"{BASE}/admin/students",
                headers={"Authorization": f"Bearer {platform}", "X-School-Id": a["id"]},
            )
            a_items = a_students.json().get("items", []) if a_students.status_code == 200 else []
            if a_items:
                sid = a_items[0]["id"]
                res = await c.get(
                    f"{BASE}/admin/students/{sid}",
                    headers={"Authorization": f"Bearer {token_b}", "X-School-Id": b["id"]},
                )
                rows.append(_row(f"跨校读他人id({b['code']})", "GET", "/admin/students/{id}", 404, res.status_code, "改 URL 中的 id"))
            else:
                missing.append("A 校没有新生，无法验证「改 id」越权")
        else:
            missing.append("B 校管理员账号不可用")

        passed = sum(1 for r in rows if r["result"] == "PASS")
        data = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total": len(rows),
            "passed": passed,
            "failed": len(rows) - passed,
            "missing": len(missing),
            "missing_items": missing,
            "resources": [{"key": k, "label": label, "path": p} for k, label, p in RESOURCES],
            "rows": rows,
        }

        from pathlib import Path

        out_dir = Path(__file__).resolve().parents[3] / "results"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "isolation-matrix.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return data
