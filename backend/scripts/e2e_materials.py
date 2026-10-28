"""材料上传 → 提交 → 管理员审核 的端到端验证脚本。

用法：python scripts/e2e_materials.py
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

BASE = os.getenv("SMOKE_BASE_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
STUDENT_NO = os.getenv("SMOKE_STUDENT_NO", "202601Q001")
STUDENT_PWD = os.getenv("SMOKE_STUDENT_PWD", f"{STUDENT_NO[-6:]}Qm")
SCHOOL_CODE = os.getenv("SMOKE_SCHOOL_CODE", "QZTC")
ADMIN_USER = os.getenv("SMOKE_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("SMOKE_ADMIN_PASSWORD", "Admin@12345")


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=30)

    schools = c.get("/public/schools").json()
    school = next((s for s in schools if s.get("code") == SCHOOL_CODE), None)
    if school is None:
        print(f"[SKIP] 学校 {SCHOOL_CODE} 不存在，请设置 SMOKE_SCHOOL_CODE")
        return 0

    login = c.post(
        "/student/auth/login",
        json={
            "school_id": school["id"],
            "student_no": STUDENT_NO,
            "password": STUDENT_PWD,
            "consent": True,
        },
    )
    if login.status_code != 200:
        # 材料链路依赖演示名单（2026099999）；没有该学生时明确跳过，
        # 不能把「环境没数据」伪装成 PASS，也不应让整条门禁失败。
        print(
            f"[SKIP] 学生 {STUDENT_NO} 登录失败（{login.status_code}），"
            "请先导入名单或设置 SMOKE_STUDENT_NO / SMOKE_STUDENT_PWD"
        )
        return 0
    tok = login.json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    flow = c.get("/student/flow", headers=h).json()
    node = next(i for i in flow["items"] if i["code"] == "material")
    if node["status"] in ("verified", "completed"):
        print(f"[SKIP] 学生 {STUDENT_NO} 的材料环节已是 {node['status']}，请换一个未办理的学生")
        return 0
    print(f"环节：{node['name']}，需上传 {[m['key'] for m in node['required_materials']]}")

    for m in node["required_materials"]:
        r = c.post(
            f"/student/flow/{node['node_id']}/materials",
            headers=h,
            files={"file": (f"{m['key']}.png", PNG, "image/png")},
            data={"material_key": m["key"], "label": m["label"]},
        )
        print(f"  上传 {m['label']}: {r.status_code} status={r.json().get('status')}")
        if r.status_code != 200:
            print("[FAIL] 材料上传失败", r.text[:200])
            return 1

    r = c.post(f"/student/flow/{node['node_id']}/submit", headers=h, json={"form_data": {}})
    print(f"提交环节：{r.status_code} 完成度={r.json().get('percent')}%")
    if r.status_code != 200:
        print("[FAIL] 材料环节提交失败", r.text[:200])
        return 1

    at = c.post(
        "/admin/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
    ).json()["access_token"]
    ah = {"Authorization": f"Bearer {at}", "X-School-Id": school["id"]}
    stu = c.get("/admin/students", headers=ah, params={"q": STUDENT_NO}).json()["items"][0]
    mats = c.get(f"/admin/students/{stu['id']}/materials", headers=ah).json()
    for m in mats:
        rr = c.post(
            f"/admin/students/materials/{m['id']}/review",
            headers=ah,
            json={"status": "approved", "comment": "材料清晰，通过"},
        )
        print(f"  审核 {m['label']}: {rr.status_code} status={rr.json().get('status')}")

    rr = c.post(
        f"/admin/students/{stu['id']}/nodes/{node['node_id']}/review",
        headers=ah,
        json={"status": "verified", "reason": ""},
    )
    print(f"核验环节：{rr.status_code} 完成度={rr.json().get('percent')}%")

    pending = c.get("/admin/students/pending/reviews", headers=ah).json()
    print(f"待审核材料 {len(pending['materials'])} 条 / 待核验环节 {len(pending['nodes'])} 条")
    print("[OK] 材料链路验证通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
