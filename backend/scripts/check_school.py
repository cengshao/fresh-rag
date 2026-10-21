"""导入后单校体检：院系/床位/点位/常见问题/新生数量。

用法：python scripts/check_school.py QZTC
"""

from __future__ import annotations

import sys

import httpx

BASE = "http://127.0.0.1:8000/api/v1"


def main() -> int:
    code = (sys.argv[1] if len(sys.argv) > 1 else "QZTC").upper()
    c = httpx.Client(base_url=BASE, timeout=30)
    token = c.post(
        "/admin/auth/login", json={"username": "admin", "password": "Admin@12345"}
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    schools = c.get("/admin/schools", headers=h).json()
    school = next((s for s in schools if s["code"] == code), None)
    if school is None:
        print(f"未找到学校 {code}")
        return 1

    hs = dict(h, **{"X-School-Id": school["id"]})
    depts = c.get("/admin/school/departments/all", headers=hs).json()
    dorms = c.get("/admin/dorm/overview", headers=hs).json()
    points = c.get("/admin/map/points/all", headers=hs).json()
    routes = c.get("/admin/map/routes/all", headers=hs).json()
    faqs = c.get("/admin/notice/faqs/all", headers=hs).json()
    flow = c.get("/admin/flow/templates", headers=hs).json()
    students = c.get("/admin/students", headers=hs, params={"size": 3}).json()

    print(f"{school['name']}（{code}）")
    print(f"  院系 {len(depts)} / 床位 {dorms['total_beds']} / 点位 {len(points)} / 路线 {len(routes)}")
    print(f"  FAQ {len(faqs)} / 流程 {flow['total']} / 新生 {students['total']}")
    for item in students["items"][:2]:
        print(f"  示例新生：{item['student_no']} {item['name']} {item.get('department_name', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
