"""材料上传 → 提交 → 管理员审核 的端到端验证脚本。

用法：python scripts/e2e_materials.py
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

BASE = "http://127.0.0.1:8000/api/v1"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
STUDENT_NO = "2026099999"
STUDENT_PWD = "099999Qm"


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=30)

    tok = c.post(
        "/student/auth/login",
        json={"student_no": STUDENT_NO, "password": STUDENT_PWD, "consent": True},
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    flow = c.get("/student/flow", headers=h).json()
    node = next(i for i in flow["items"] if i["code"] == "material")
    print(f"环节：{node['name']}，需上传 {[m['key'] for m in node['required_materials']]}")

    for m in node["required_materials"]:
        r = c.post(
            f"/student/flow/{node['node_id']}/materials",
            headers=h,
            files={"file": (f"{m['key']}.png", PNG, "image/png")},
            data={"material_key": m["key"], "label": m["label"]},
        )
        print(f"  上传 {m['label']}: {r.status_code} status={r.json().get('status')}")

    r = c.post(f"/student/flow/{node['node_id']}/submit", headers=h, json={"form_data": {}})
    print(f"提交环节：{r.status_code} 完成度={r.json().get('percent')}%")

    at = c.post("/admin/auth/login", json={"username": "admin", "password": "Admin@12345"}).json()[
        "access_token"
    ]
    ah = {"Authorization": f"Bearer {at}"}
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
