"""本地演示脚本：把演示新生密码重置为默认规则（学号后 6 位 + Qm）。

用法：python scripts/reset_demo_password.py 2026010101 Test@2026pass
"""

from __future__ import annotations

import sys

import httpx

BASE = "http://127.0.0.1:8000/api/v1"


def main() -> int:
    no = sys.argv[1] if len(sys.argv) > 1 else "2026010101"
    current = sys.argv[2] if len(sys.argv) > 2 else "Test@2026pass"
    default = f"{no[-6:]}Qm"

    c = httpx.Client(base_url=BASE, timeout=30)
    schools = c.get("/public/schools").json()
    school_id = next(s["id"] for s in schools if s["code"] == "QMU")

    login = c.post(
        "/student/auth/login",
        json={"school_id": school_id, "student_no": no, "password": current, "consent": True},
    )
    if login.status_code != 200:
        print("登录失败：", login.text)
        return 1
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    res = c.post(
        "/student/auth/change-password",
        headers=headers,
        json={"old_password": current, "new_password": default},
    )
    print(f"重置为 {default}：{res.status_code} {res.json()}")
    return 0 if res.status_code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
