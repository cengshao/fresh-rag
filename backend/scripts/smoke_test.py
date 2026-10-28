"""端到端冒烟脚本：不启动服务器，直接调用 ASGI 应用验证主链路。

用法：python scripts/smoke_test.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.db.init_db import init_db
from app.main import app


def show(title: str, data) -> None:
    text = str(data)
    print(f"\n=== {title} ===")
    print(text[:600])


async def main() -> int:
    await init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as client:
        r = await client.get("/healthz")
        show("健康检查", r.json())

        r = await client.post(
            "/api/v1/admin/auth/login",
            json={
                "username": os.getenv("SMOKE_ADMIN_USER", "admin"),
                "password": os.getenv("SMOKE_ADMIN_PASSWORD", "Admin@12345"),
            },
        )
        if r.status_code != 200:
            print("登录失败", r.status_code, r.text[:400])
            return 1
        token = r.json()["access_token"]
        auth = {"Authorization": f"Bearer {token}"}
        show("管理员登录", {"status": r.status_code, "expires_in": r.json()["expires_in"]})

        # 平台超管需要显式选择学校，否则 /admin/school/* 的租户上下文为空
        schools = (await client.get("/api/v1/admin/schools", headers=auth)).json()
        school_code = os.getenv("SMOKE_SCHOOL_CODE", "QZTC")
        target = next(
            (s for s in schools if s.get("code") == school_code),
            schools[0] if schools else None,
        )
        school_id = target["id"] if target else None
        if school_id:
            auth["X-School-Id"] = school_id

        r = await client.get("/api/v1/admin/school", headers=auth)
        show("学校信息", r.json().get("name"))

        r = await client.get("/api/v1/admin/school/campuses/all", headers=auth)
        campuses = r.json()
        if isinstance(campuses, dict):
            campuses = campuses.get("items", [])
        show("校区", [(c["name"], c["id"]) for c in campuses])
        campus_id = campuses[0]["id"]

        r = await client.get("/api/v1/admin/flow/templates", headers=auth)
        show("流程模板", [(t["name"], t["node_count"], t["is_active"]) for t in r.json()["items"]])

        r = await client.get("/api/v1/admin/knowledge/documents", headers=auth)
        docs = r.json()["items"]
        show("知识库文档", [(d["title"], d["status"]) for d in docs])

        # 建索引
        from app.rag.indexer import index_document

        for doc in docs:
            if doc["status"] != "ready":
                res = await index_document(doc["id"])
                show(f"索引 {doc['title']}", res)

        r = await client.post(
            "/api/v1/admin/knowledge/search",
            headers=auth,
            json={"query": "报到需要带哪些材料", "campus_id": campus_id, "rerank_top_n": 3},
        )
        hits = r.json()
        show("检索测试", f"命中 {len(hits['hits'])} 条，耗时 {hits['latency_ms']}ms")
        for h in hits["hits"][:3]:
            print(f"  - [{h['rerank_score']:.3f}] {h['document_title']} :: {h['content'][:60]}")

        r = await client.post(
            "/api/v1/admin/knowledge/ask",
            headers=auth,
            json={"question": "报到需要带哪些材料？", "campus_id": campus_id},
        )
        show("问答测试", r.json().get("answer", "")[:400])

        r = await client.post(
            "/api/v1/student/auth/login",
            json={
                "school_id": school_id,
                "student_no": os.getenv("SMOKE_STUDENT_NO", "202601Q001"),
                "password": os.getenv("SMOKE_STUDENT_PWD", "01Q001Qm"),
                "consent": True,
            },
        )
        if r.status_code != 200:
            print("学生登录失败", r.status_code, r.text[:400])
            return 1
        s_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
        show("学生登录", r.json()["must_change_password"])

        r = await client.get("/api/v1/student/home", headers=s_auth)
        home = r.json()
        show("学生首页", {
            "name": home["student"]["name"],
            "progress": home["progress"]["percent"],
            "todo": home["todo_count"],
            "notices": len(home["notices"]),
        })

        r = await client.get("/api/v1/student/flow", headers=s_auth)
        flow = r.json()
        show("报到流程", [(i["name"], i["status"], i["can_submit"]) for i in flow["items"]])

        # 提交一个可提交环节
        target = next((i for i in flow["items"] if i["can_submit"]), None)
        if target:
            body = {"form_data": {}}
            for f in target["form_fields"]:
                if f.get("required"):
                    body["form_data"][f["key"]] = f.get("options", ["测试"])[0] if f.get("options") else "测试值"
            r = await client.post(
                f"/api/v1/student/flow/{target['node_id']}/submit", headers=s_auth, json=body
            )
            show(f"提交环节 {target['name']}", {"status": r.status_code, "percent": r.json().get("percent")})

        r = await client.get(
            "/api/v1/public/map",
            params={"campus_id": campus_id, "school_id": school_id},
        )
        mp = r.json()
        if "points" not in mp:
            print("[FAIL] 地图接口返回异常", r.status_code, mp)
            return 1
        show("地图数据", {"points": len(mp["points"]), "routes": len(mp["routes"])})

        r = await client.get("/api/v1/admin/system/dashboard", headers=auth, params={"campus_id": campus_id})
        show("仪表盘", {k: v for k, v in r.json().items() if k in ("student", "active_flow")})

    print("\n[OK] 全部冒烟检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
