"""本地演示脚本：释放指定学生的床位，便于测试选床流程。

用法：python scripts/release_demo_bed.py 林知遥
"""

from __future__ import annotations

import sys

import httpx

BASE = "http://127.0.0.1:8000/api/v1"


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "林知遥"
    c = httpx.Client(base_url=BASE, timeout=30)
    token = c.post(
        "/admin/auth/login", json={"username": "qmu_admin", "password": "School@12345"}
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    overview = c.get("/admin/dorm/overview", headers=h).json()
    for room in overview["rooms"]:
        for bed in room["beds"]:
            if bed["student_name"] == name:
                res = c.post(f"/admin/dorm/beds/{bed['id']}/release", headers=h)
                print(f"释放 {name} 的床位 {room['room_no']}-{bed['bed_no']}：{res.status_code}")
                return 0
    print(f"未找到 {name} 的床位")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
