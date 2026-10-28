"""多租户冒烟验证：平台超管建校 → 切换租户 → 学校管理员隔离 → H5 选校登录。

用法：python scripts/smoke_tenant.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

BASE = os.getenv("SMOKE_BASE_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
ADMIN_USER = os.getenv("SMOKE_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("SMOKE_ADMIN_PASSWORD", "Admin@12345")


def ok(label: str, cond: bool, extra: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{(' ' + extra) if extra else ''}")
    if not cond:
        raise SystemExit(1)


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=30)

    # 1. 公开学校列表
    schools = c.get("/public/schools").json()
    ok("公开学校列表非空", len(schools) >= 1, f"count={len(schools)}")
    demo_code = os.getenv("SMOKE_SCHOOL_CODE", "QZTC")
    qmu = next((s for s in schools if s["code"] == demo_code), schools[0])
    demo_no = os.getenv("SMOKE_STUDENT_NO", "202601Q001")
    demo_pwd = os.getenv("SMOKE_STUDENT_PWD", "01Q001Qm")

    # 2. 平台超管登录
    login = c.post(
        "/admin/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
    ).json()
    ok("平台超管登录", login["is_platform_admin"] and login["need_school_select"])
    ph = {"Authorization": f"Bearer {login['access_token']}"}

    # 3. 缺 X-School-Id → 400
    res = c.get("/admin/school", headers=ph)
    ok("平台超管缺学校头返回 400", res.status_code == 400, res.text[:80])

    # 4. 学校列表（平台级）
    res = c.get("/admin/schools", headers=ph)
    ok("学校列表可访问", res.status_code == 200, f"count={len(res.json())}")

    # 5. 新建学校（模板初始化 + 管理员）
    payload = {
        "name": "临江理工大学",
        "code": "LJUT",
        "short_name": "临理工",
        "theme_color": "#0E8BFF",
        "hotline": "025-9999 0000",
        "campuses": [{"name": "主校区", "code": "MAIN", "address": "江苏省南京市江宁区临江路 8 号",
                      "longitude": 118.85, "latitude": 31.95}],
        "init_mode": "template",
        "admin": {"username": "ljut_admin", "password": "Ljut@12345", "name": "临理工管理员"},
    }
    res = c.post("/admin/schools", headers=ph, json=payload)
    if res.status_code == 409:
        created = c.get("/admin/schools", headers=ph).json()
        target = next(s for s in created if s["code"] == "LJUT")
        school_id, campus_id = target["id"], None
        print("[SKIP] 学校已存在，复用")
    else:
        ok("新建学校成功", res.status_code == 200, res.text[:120])
        body = res.json()
        school_id, campus_id = body["school_id"], body["campus_id"]
        ok("模板初始化生成院系", body["stats"]["departments"] >= 3, str(body["stats"]))
        ok("模板初始化生成流程节点", body["stats"]["flow_nodes"] == 6)

    # 6. 超管带 X-School-Id 访问租户接口
    th = {**ph, "X-School-Id": school_id}
    res = c.get("/admin/school", headers=th)
    ok("超管切换学校读取校情", res.status_code == 200 and res.json()["code"] == "LJUT")
    res = c.get("/admin/school/departments", headers=th)
    ok("新学校院系按租户隔离", res.status_code == 200, f"total={res.json()['total']}")

    # 7. 学校管理员登录：首次登录必须先改密，再看本校
    admin_pwd = "Ljut@12345"
    sl_res = c.post("/admin/auth/login", json={"username": "ljut_admin", "password": admin_pwd})
    if sl_res.status_code != 200:
        admin_pwd = "Ljut@2026new"
        sl_res = c.post("/admin/auth/login", json={"username": "ljut_admin", "password": admin_pwd})
    ok("学校管理员登录", sl_res.status_code == 200, sl_res.text[:80])
    sl = sl_res.json()
    if sl.get("must_change_password"):
        changed = c.post(
            "/admin/auth/change-password",
            headers={"Authorization": f"Bearer {sl['access_token']}"},
            json={"old_password": admin_pwd, "new_password": "Ljut@2026new"},
        )
        ok("学校管理员首次登录强制改密", changed.status_code == 200, changed.text[:80])
        admin_pwd = "Ljut@2026new"
        sl = c.post(
            "/admin/auth/login", json={"username": "ljut_admin", "password": admin_pwd}
        ).json()
    ok("学校管理员登录后归属本校", not sl["is_platform_admin"] and sl["school_name"] == "临江理工大学")
    sh = {"Authorization": f"Bearer {sl['access_token']}"}
    res = c.get("/admin/school", headers=sh)
    ok("学校管理员直接读本校", res.status_code == 200)
    res = c.get("/admin/school", headers={**sh, "X-School-Id": qmu["id"]})
    ok("学校管理员跨校访问被拒", res.status_code == 404, str(res.status_code))
    res = c.get("/admin/schools", headers=sh)
    ok("学校管理员不能建校/看学校列表", res.status_code == 403, str(res.status_code))

    # 8. 平台统计
    res = c.get("/admin/schools/platform/stats", headers=ph)
    ok("平台总览统计", res.status_code == 200 and res.json()["school_count"] >= 2, str(res.json()))

    # 9. H5 选校登录（启明大学演示新生）
    home = c.get("/public/school", params={"school_id": qmu["id"]}).json()
    ok("H5 学校详情按校返回", home["code"] == demo_code, home["name"])
    st = c.post("/student/auth/login", json={
        "school_id": qmu["id"], "student_no": demo_no,
        "password": demo_pwd, "consent": True,
    })
    ok("新生按学校登录", st.status_code == 200, st.text[:80])
    sth = {"Authorization": f"Bearer {st.json()['access_token']}"}
    res = c.get("/student/home", headers=sth)
    ok(
        "新生首页数据",
        res.status_code == 200 and res.json()["school"].get("name") == qmu["name"],
    )

    # 10. 同校同学号唯一、跨校可重复
    res = c.post("/student/auth/login", json={
        "school_id": school_id, "student_no": demo_no,
        "password": demo_pwd,
    })
    ok("跨校同学号不能登录他校", res.status_code == 401, str(res.status_code))

    print("\n[OK] 多租户冒烟全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
