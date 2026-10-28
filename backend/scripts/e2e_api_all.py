"""API 全链路验证：覆盖 OpenAPI 全部业务路由，并输出覆盖 diff。

设计原则：
- 所有写操作只落在 review-e2e.db 副本；
- 每个调用记录 (method, 模板路径)，跑完与 /openapi.json 做差集；
- 失败不中断，最后统一输出失败清单，便于一次修完；
- 需要业务数据的接口先造数据（临时学校/学生/模板/文档/消息）。

用法：
    python scripts/e2e_api_all.py --port 8027
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
RESULTS = ROOT / "results" / "e2e-20261026"
DB = BACKEND / "data" / "review-e2e.db"

METHODS = ("get", "post", "put", "patch", "delete")
HITS: set[tuple[str, str]] = set()
FAILS: list[dict] = []
SKIPS: list[str] = []


def _now_suffix() -> str:
    return datetime.now().strftime("%m%d%H%M%S")


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.client = httpx.Client(base_url=self.base, timeout=120)
        self.covered: set[tuple[str, str]] = set()

    def call(
        self,
        method: str,
        path: str,
        *,
        tmpl: str | None = None,
        expect: tuple[int, ...] = (200,),
        negative: str = "",
        **kwargs,
    ) -> httpx.Response:
        response = self.client.request(method.upper(), path, **kwargs)
        key = (method.upper(), tmpl or path)
        self.covered.add(key)
        HITS.add(key)
        created_ok = response.status_code == 201 and 200 in expect
        if response.status_code not in expect and not created_ok:
            FAILS.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "tmpl": key[1],
                    "status": response.status_code,
                    "expect": list(expect),
                    "body": response.text[:400],
                    "negative": negative,
                }
            )
        return response

    def stream(self, path: str, *, tmpl: str | None = None, **kwargs) -> str:
        with self.client.stream("POST", path, **kwargs) as response:
            key = ("POST", tmpl or path)
            self.covered.add(key)
            HITS.add(key)
            if response.status_code != 200:
                FAILS.append(
                    {
                        "method": "POST",
                        "path": path,
                        "tmpl": key[1],
                        "status": response.status_code,
                        "expect": [200],
                        "body": "",
                    }
                )
            return "".join(response.iter_text())


def _json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _list(resp: httpx.Response) -> list:
    try:
        data = resp.json()
        return data if isinstance(data, list) else data.get("items", [])
    except Exception:
        return []


def _walk_free_beds(node) -> list[dict]:
    found: list[dict] = []
    if isinstance(node, dict):
        if node.get("status") == "free" and node.get("id"):
            found.append(node)
        for value in node.values():
            found.extend(_walk_free_beds(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_free_beds(item))
    return found


def reset_student_flow(student_no: str) -> None:
    """把主学生的材料/核验环节重置为待办，保证每次运行都能走完整链路。"""
    import sqlite3

    conn = sqlite3.connect(DB)
    try:
        row = conn.execute(
            "select id from students where student_no = ?", (student_no,)
        ).fetchone()
        if not row:
            return
        sid = row[0]
        conn.execute("delete from materials where student_id = ?", (sid,))
        conn.execute(
            """
            update student_flow_progress
            set status = 'pending', submitted_at = null, verified_at = null,
                verifier_id = null, verifier_name = '', reject_reason = '', remark = ''
            where student_id = ?
              and node_id in (select id from flow_nodes where code in ('material', 'verify'))
            """,
            (sid,),
        )
        conn.execute(
            "update students set progress_percent = 15, checkin_status = 'in_progress' where id = ?",
            (sid,),
        )
        # 释放该学生名下的床位与锁，保证选床流程每次都能重跑
        conn.execute(
            """
            update dorm_beds
            set status = 'free', student_id = null, locked_by = null, locked_until = null
            where student_id = ? or locked_by = ?
            """,
            (sid, sid),
        )
        conn.commit()
    finally:
        conn.close()


def _walk_items(node, key: str) -> list[dict]:
    found: list[dict] = []
    if isinstance(node, dict):
        if isinstance(node.get(key), list):
            found.extend([x for x in node[key] if isinstance(x, dict)])
        for value in node.values():
            found.extend(_walk_items(value, key))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_items(item, key))
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8027)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    RESULTS.mkdir(parents=True, exist_ok=True)
    reset_student_flow("202601Q001")

    env = os.environ.copy()
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "DATABASE_URL": f"sqlite+aiosqlite:///{DB.as_posix()}",
            "SEED_ON_STARTUP": "false",
            "RATE_LIMIT_ENABLED": "false",
            "STUDENT_REQUIRE_ACTIVATION": "true",
        }
    )
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for _ in range(80):
            try:
                if httpx.get(f"{base}/healthz", timeout=2).status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(0.5)
        else:
            print("server not ready")
            return 1

        run_suite(Api(base))
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()

    write_reports()
    return 0 if not FAILS else 1


def run_suite(api: Api) -> None:
    suffix = _now_suffix()

    # ---------- public ----------
    api.call("GET", "/healthz")
    api.call("GET", "/api/v1/public/consent")
    schools = _list(api.call("GET", "/api/v1/public/schools"))
    if not schools:
        print("no schools")
        return
    qmu = next((s for s in schools if s.get("code") == "QZTC"), schools[0])
    qmu_id = qmu["id"]
    api.call("GET", "/api/v1/public/config", params={"school_id": qmu_id})
    api.call("GET", "/api/v1/public/school", params={"school_id": qmu_id})
    notices = _list(api.call("GET", "/api/v1/public/notices", params={"school_id": qmu_id}))
    if notices:
        api.call(
            "GET",
            f"/api/v1/public/notices/{notices[0]['id']}",
            tmpl="/api/v1/public/notices/{notice_id}",
            params={"school_id": qmu_id},
        )
    api.call("GET", "/api/v1/public/faqs", params={"school_id": qmu_id})
    api.call("GET", "/api/v1/public/map", params={"school_id": qmu_id})
    api.call("GET", "/metrics")
    api.call("GET", "/readyz")

    # ---------- admin auth ----------
    login = api.call(
        "POST",
        "/api/v1/admin/auth/login",
        json={"username": "admin", "password": "Admin@12345"},
    )
    admin_token = login.json()["access_token"]
    ph = {"Authorization": f"Bearer {admin_token}"}
    api.call("GET", "/api/v1/admin/auth/me", headers=ph)
    api.call("GET", "/api/v1/admin/auth/permissions", headers=ph)

    schools_admin = _list(api.call("GET", "/api/v1/admin/schools", headers=ph))
    qmu_admin = next((s for s in schools_admin if s.get("code") == "QZTC"), schools_admin[0])
    qmu_id = qmu_admin["id"]
    ah = {**ph, "X-School-Id": qmu_id}

    # ---------- school config & org ----------
    api.call("GET", "/api/v1/admin/school", headers=ah)
    api.call("PUT", "/api/v1/admin/school", headers=ah, json={"service_hours": "8:00-18:00"})
    api.call("GET", "/api/v1/admin/school/overview", headers=ah)
    campus_list = _list(api.call("GET", "/api/v1/admin/school/campuses/all", headers=ah))
    campus_id = campus_list[0]["id"]
    dept_list = _list(
        api.call(
            "GET",
            "/api/v1/admin/school/departments/all",
            headers=ah,
            params={"campus_id": campus_id},
        )
    )
    major_list = _list(
        api.call(
            "GET",
            "/api/v1/admin/school/majors/all",
            headers=ah,
            params={"parent_id": dept_list[0]["id"]},
        )
    )
    dorm_list = _list(
        api.call(
            "GET",
            "/api/v1/admin/school/dorms/all",
            headers=ah,
            params={"campus_id": campus_id},
        )
    )

    # campuses CRUD (独立新校区，最后删)
    new_campus = api.call(
        "POST",
        "/api/v1/admin/school/campuses",
        headers=ah,
        json={"name": f"评审校区{suffix}", "code": f"RV{suffix}"},
    ).json()
    api.call(
        "GET",
        f"/api/v1/admin/school/campuses/{new_campus['id']}",
        tmpl="/api/v1/admin/school/campuses/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/school/campuses/{new_campus['id']}",
        tmpl="/api/v1/admin/school/campuses/{item_id}",
        headers=ah,
        json={"address": "评审地址"},
    )
    api.call("GET", "/api/v1/admin/school/campuses", headers=ah, params={"page": 1, "size": 10})
    api.call(
        "DELETE",
        f"/api/v1/admin/school/campuses/{new_campus['id']}",
        tmpl="/api/v1/admin/school/campuses/{item_id}",
        headers=ah,
    )

    # departments CRUD
    new_dept = api.call(
        "POST",
        "/api/v1/admin/school/departments",
        headers=ah,
        json={"name": f"评审学院{suffix}", "campus_id": campus_id},
    ).json()
    api.call(
        "GET",
        f"/api/v1/admin/school/departments/{new_dept['id']}",
        tmpl="/api/v1/admin/school/departments/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/school/departments/{new_dept['id']}",
        tmpl="/api/v1/admin/school/departments/{item_id}",
        headers=ah,
        json={"description": "评审"},
    )
    api.call("GET", "/api/v1/admin/school/departments", headers=ah, params={"page": 1, "size": 10})

    # majors CRUD
    new_major = api.call(
        "POST",
        "/api/v1/admin/school/majors",
        headers=ah,
        json={"name": f"评审专业{suffix}", "department_id": new_dept["id"]},
    ).json()
    api.call(
        "GET",
        f"/api/v1/admin/school/majors/{new_major['id']}",
        tmpl="/api/v1/admin/school/majors/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/school/majors/{new_major['id']}",
        tmpl="/api/v1/admin/school/majors/{item_id}",
        headers=ah,
        json={"tuition": "5000"},
    )
    api.call("GET", "/api/v1/admin/school/majors", headers=ah, params={"page": 1, "size": 10})

    # dorms CRUD
    new_dorm = api.call(
        "POST",
        "/api/v1/admin/school/dorms",
        headers=ah,
        json={"name": f"评审宿舍{suffix}", "campus_id": campus_id, "floors": 2, "rooms": 1, "capacity": 4},
    ).json()
    api.call(
        "GET",
        f"/api/v1/admin/school/dorms/{new_dorm['id']}",
        tmpl="/api/v1/admin/school/dorms/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/school/dorms/{new_dorm['id']}",
        tmpl="/api/v1/admin/school/dorms/{item_id}",
        headers=ah,
        json={"description": "评审"},
    )
    api.call("GET", "/api/v1/admin/school/dorms", headers=ah, params={"page": 1, "size": 10})

    # checkin points
    new_point = api.call(
        "POST",
        "/api/v1/admin/school/checkin-points",
        headers=ah,
        json={"name": f"评审报到点{suffix}", "campus_id": campus_id},
    ).json()
    api.call(
        "GET",
        f"/api/v1/admin/school/checkin-points/{new_point['id']}",
        tmpl="/api/v1/admin/school/checkin-points/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/school/checkin-points/{new_point['id']}",
        tmpl="/api/v1/admin/school/checkin-points/{item_id}",
        headers=ah,
        json={"address": "评审点"},
    )
    api.call(
        "GET", "/api/v1/admin/school/checkin-points", headers=ah, params={"page": 1, "size": 10}
    )
    api.call(
        "GET", "/api/v1/admin/school/checkin-points/all", headers=ah, params={"campus_id": campus_id}
    )

    # 清理 org（顺序：专业→院系）
    api.call(
        "DELETE",
        f"/api/v1/admin/school/majors/{new_major['id']}",
        tmpl="/api/v1/admin/school/majors/{item_id}",
        headers=ah,
    )
    api.call(
        "DELETE",
        f"/api/v1/admin/school/departments/{new_dept['id']}",
        tmpl="/api/v1/admin/school/departments/{item_id}",
        headers=ah,
    )
    api.call(
        "DELETE",
        f"/api/v1/admin/school/checkin-points/{new_point['id']}",
        tmpl="/api/v1/admin/school/checkin-points/{item_id}",
        headers=ah,
    )

    # ---------- flow templates ----------
    templates = _list(api.call("GET", "/api/v1/admin/flow/templates", headers=ah))
    active_template = next((t for t in templates if t.get("is_active")), templates[0])
    new_tpl = api.call(
        "POST",
        "/api/v1/admin/flow/templates",
        headers=ah,
        json={
            "campus_id": campus_id,
            "name": f"评审流程{suffix}",
            "code": f"review{suffix}",
            "nodes": [
                {
                    "code": "info",
                    "name": "信息确认",
                    "order_no": 1,
                    "node_type": "form",
                    "form_fields": [
                        {"key": "phone", "label": "手机号", "type": "text", "required": True}
                    ],
                }
            ],
        },
    ).json()
    tpl_id = new_tpl["id"]
    api.call(
        "GET",
        f"/api/v1/admin/flow/templates/{tpl_id}",
        tmpl="/api/v1/admin/flow/templates/{template_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/flow/templates/{tpl_id}",
        tmpl="/api/v1/admin/flow/templates/{template_id}",
        headers=ah,
        json={"name": f"评审流程{suffix}-改"},
    )
    api.call(
        "POST",
        f"/api/v1/admin/flow/templates/{tpl_id}/validate",
        tmpl="/api/v1/admin/flow/templates/{template_id}/validate",
        headers=ah,
        expect=(200, 422),
    )
    api.call(
        "POST",
        f"/api/v1/admin/flow/templates/{tpl_id}/publish",
        tmpl="/api/v1/admin/flow/templates/{template_id}/publish",
        headers=ah,
        expect=(200, 422),
    )
    dup = api.call(
        "POST",
        f"/api/v1/admin/flow/templates/{tpl_id}/duplicate",
        tmpl="/api/v1/admin/flow/templates/{template_id}/duplicate",
        headers=ah,
        expect=(200, 201),
    )
    api.call(
        "POST",
        f"/api/v1/admin/flow/templates/{tpl_id}/activate",
        tmpl="/api/v1/admin/flow/templates/{template_id}/activate",
        headers=ah,
        expect=(200, 409, 422),
    )
    # 恢复原模板
    if active_template.get("id") != tpl_id:
        api.call(
            "POST",
            f"/api/v1/admin/flow/templates/{active_template['id']}/activate",
            tmpl="/api/v1/admin/flow/templates/{template_id}/activate",
            headers=ah,
            expect=(200, 409, 422),
        )
    api.call(
        "DELETE",
        f"/api/v1/admin/flow/templates/{tpl_id}",
        tmpl="/api/v1/admin/flow/templates/{template_id}",
        headers=ah,
        expect=(200, 409),
    )
    if dup.status_code in (200, 201):
        dup_id = dup.json().get("id")
        if dup_id:
            api.call(
                "DELETE",
                f"/api/v1/admin/flow/templates/{dup_id}",
                tmpl="/api/v1/admin/flow/templates/{template_id}",
                headers=ah,
                expect=(200, 409),
            )

    # ---------- map ----------
    p1 = api.call(
        "POST",
        "/api/v1/admin/map/points",
        headers=ah,
        json={"name": f"评审点A{suffix}", "campus_id": campus_id, "longitude": 118.6, "latitude": 24.9},
    ).json()
    p2 = api.call(
        "POST",
        "/api/v1/admin/map/points",
        headers=ah,
        json={"name": f"评审点B{suffix}", "campus_id": campus_id, "longitude": 118.61, "latitude": 24.91},
    ).json()
    api.call("GET", "/api/v1/admin/map/points", headers=ah, params={"page": 1, "size": 10})
    api.call("GET", "/api/v1/admin/map/points/all", headers=ah, params={"campus_id": campus_id})
    api.call(
        "GET",
        f"/api/v1/admin/map/points/{p1['id']}",
        tmpl="/api/v1/admin/map/points/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/map/points/{p1['id']}",
        tmpl="/api/v1/admin/map/points/{item_id}",
        headers=ah,
        json={"description": "评审"},
    )
    route = api.call(
        "POST",
        "/api/v1/admin/map/routes",
        headers=ah,
        json={
            "name": f"评审路线{suffix}",
            "campus_id": campus_id,
            "from_point_id": p1["id"],
            "to_point_id": p2["id"],
        },
    ).json()
    api.call("GET", "/api/v1/admin/map/routes", headers=ah, params={"page": 1, "size": 10})
    api.call("GET", "/api/v1/admin/map/routes/all", headers=ah, params={"campus_id": campus_id})
    api.call(
        "GET",
        f"/api/v1/admin/map/routes/{route['id']}",
        tmpl="/api/v1/admin/map/routes/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/map/routes/{route['id']}",
        tmpl="/api/v1/admin/map/routes/{item_id}",
        headers=ah,
        json={"duration_min": 5},
    )
    api.call(
        "POST",
        f"/api/v1/admin/map/routes/{route['id']}/estimate",
        tmpl="/api/v1/admin/map/routes/{route_id}/estimate",
        headers=ah,
        expect=(200, 400),
    )
    api.call("GET", "/api/v1/admin/map/summary", headers=ah, params={"campus_id": campus_id})
    api.call("GET", "/api/v1/admin/map/amap-config", headers=ah)
    api.call("PUT", "/api/v1/admin/map/amap-config", headers=ah, json={"js_key": ""})
    api.call(
        "DELETE",
        f"/api/v1/admin/map/routes/{route['id']}",
        tmpl="/api/v1/admin/map/routes/{item_id}",
        headers=ah,
    )
    api.call(
        "DELETE",
        f"/api/v1/admin/map/points/{p1['id']}",
        tmpl="/api/v1/admin/map/points/{item_id}",
        headers=ah,
    )
    api.call(
        "DELETE",
        f"/api/v1/admin/map/points/{p2['id']}",
        tmpl="/api/v1/admin/map/points/{item_id}",
        headers=ah,
    )

    # ---------- notices / faqs ----------
    faq = api.call(
        "POST",
        "/api/v1/admin/notice/faqs",
        headers=ah,
        json={"question": f"评审问题{suffix}", "answer": "评审答案", "is_hot": True},
    ).json()
    api.call("GET", "/api/v1/admin/notice/faqs", headers=ah, params={"page": 1, "size": 10})
    api.call("GET", "/api/v1/admin/notice/faqs/all", headers=ah)
    api.call(
        "GET",
        f"/api/v1/admin/notice/faqs/{faq['id']}",
        tmpl="/api/v1/admin/notice/faqs/{item_id}",
        headers=ah,
    )
    api.call(
        "PUT",
        f"/api/v1/admin/notice/faqs/{faq['id']}",
        tmpl="/api/v1/admin/notice/faqs/{item_id}",
        headers=ah,
        json={"answer": "评审答案-改"},
    )
    notice = api.call(
        "POST",
        "/api/v1/admin/notice/notices",
        headers=ah,
        json={"title": f"评审公告{suffix}", "content": "内容", "status": "published"},
    ).json()
    api.call("GET", "/api/v1/admin/notice/notices", headers=ah, params={"page": 1, "size": 10})
    api.call(
        "PUT",
        f"/api/v1/admin/notice/notices/{notice['id']}",
        tmpl="/api/v1/admin/notice/notices/{notice_id}",
        headers=ah,
        json={"summary": "评审"},
    )
    api.call(
        "GET",
        f"/api/v1/public/notices/{notice['id']}",
        tmpl="/api/v1/public/notices/{notice_id}",
        params={"school_id": qmu_id},
    )
    api.call(
        "DELETE",
        f"/api/v1/admin/notice/faqs/{faq['id']}",
        tmpl="/api/v1/admin/notice/faqs/{item_id}",
        headers=ah,
    )
    api.call(
        "POST",
        "/api/v1/admin/platform/announcements",
        headers=ph,
        json={"title": f"平台公告{suffix}", "content": "平台公告内容"},
        expect=(200, 201, 409),
    )
    api.call("GET", "/api/v1/admin/platform/school-templates", headers=ph)
    api.call("GET", "/api/v1/admin/schools/platform/stats", headers=ph)

    # ---------- students ----------
    api.call("GET", "/api/v1/admin/students/import-template", headers=ah)
    api.call("GET", "/api/v1/admin/students/export", headers=ah)
    api.call("GET", "/api/v1/admin/students/stats", headers=ah)
    api.call("GET", "/api/v1/admin/students", headers=ah, params={"page": 1, "size": 5})
    temp_no = f"RV{suffix}"
    temp_student = api.call(
        "POST",
        "/api/v1/admin/students",
        headers=ah,
        json={
            "campus_id": campus_id,
            "student_no": temp_no,
            "name": "评审学生",
            "gender": "男",
            "department_id": dept_list[0]["id"],
            "major_id": major_list[0]["id"] if major_list else None,
            "id_card": "350500200801011234",
        },
    ).json()
    temp_id = temp_student.get("id")
    if temp_id:
        api.call(
            "GET",
            f"/api/v1/admin/students/{temp_id}",
            tmpl="/api/v1/admin/students/{student_id}",
            headers=ah,
        )
        api.call(
            "PUT",
            f"/api/v1/admin/students/{temp_id}",
            tmpl="/api/v1/admin/students/{student_id}",
            headers=ah,
            json={"phone": "13900001111"},
        )
        api.call(
            "GET",
            f"/api/v1/admin/students/{temp_id}/materials",
            tmpl="/api/v1/admin/students/{student_id}/materials",
            headers=ah,
        )
        api.call(
            "GET",
            f"/api/v1/admin/students/{temp_id}/progress",
            tmpl="/api/v1/admin/students/{student_id}/progress",
            headers=ah,
        )
        api.call(
            "POST",
            f"/api/v1/admin/students/{temp_id}/reset-activation",
            tmpl="/api/v1/admin/students/{student_id}/reset-activation",
            headers=ah,
            expect=(200, 422),
        )

    # import CSV
    csv_body = (
        "学号,姓名,性别,学院,专业,班级,手机号,宿舍楼,身份证号\n"
        f"RVIMP{suffix},导入评审,男,,, ,13900002222,,350500200701011234\n"
    ).encode("utf-8")
    api.call(
        "POST",
        "/api/v1/admin/students/import",
        headers=ah,
        data={"campus_id": campus_id},
        files={"file": (f"import{suffix}.csv", csv_body, "text/csv")},
    )

    # main QZTC student for flow/checkin
    main_list = _list(
        api.call("GET", "/api/v1/admin/students", headers=ah, params={"q": "202601Q001"})
    )
    main_student = main_list[0] if main_list else None
    main_id = main_student.get("id") if main_student else temp_id
    main_no = main_student.get("student_no") if main_student else temp_no

    # ---------- platform school lifecycle ----------
    new_school = api.call(
        "POST",
        "/api/v1/admin/schools",
        headers=ph,
        json={
            "name": f"评审大学{suffix}",
            "code": f"RVU{suffix}",
            "init_mode": "template",
            "campuses": [{"name": "主校区", "code": "MAIN"}],
            "admin": {"username": f"rv_admin_{suffix}", "password": "Review@12345", "name": "评审管理员"},
        },
    ).json()
    new_school_id = new_school.get("school_id")
    if new_school_id:
        api.call(
            "GET",
            f"/api/v1/admin/schools/{new_school_id}",
            tmpl="/api/v1/admin/schools/{school_id}",
            headers=ph,
        )
        api.call(
            "PUT",
            f"/api/v1/admin/schools/{new_school_id}",
            tmpl="/api/v1/admin/schools/{school_id}",
            headers=ph,
            json={"short_name": "评审"},
        )
        api.call(
            "GET",
            f"/api/v1/admin/schools/{new_school_id}/admins",
            tmpl="/api/v1/admin/schools/{school_id}/admins",
            headers=ph,
        )
        api.call(
            "POST",
            f"/api/v1/admin/schools/{new_school_id}/admins",
            tmpl="/api/v1/admin/schools/{school_id}/admins",
            headers=ph,
            json={"username": f"rv_admin2_{suffix}", "password": "Review@12345"},
            expect=(200, 201, 409),
        )
        api.call(
            "GET",
            f"/api/v1/admin/schools/{new_school_id}/campuses",
            tmpl="/api/v1/admin/schools/{school_id}/campuses",
            headers=ph,
        )
        api.call(
            "GET",
            f"/api/v1/admin/platform/schools/{new_school_id}/usage",
            tmpl="/api/v1/admin/platform/schools/{school_id}/usage",
            headers=ph,
        )
        exported = api.call(
            "GET",
            f"/api/v1/admin/platform/schools/{new_school_id}/export-config",
            tmpl="/api/v1/admin/platform/schools/{school_id}/export-config",
            headers=ph,
        )
        config = _json(exported).get("config") or _json(exported)
        api.call(
            "POST",
            f"/api/v1/admin/platform/schools/{new_school_id}/import-config",
            tmpl="/api/v1/admin/platform/schools/{school_id}/import-config",
            headers=ph,
            json={"config": config, "mode": "append"},
            expect=(200, 201, 422),
        )
        api.call(
            "POST",
            f"/api/v1/admin/schools/{new_school_id}/clone-config",
            tmpl="/api/v1/admin/schools/{school_id}/clone-config",
            headers=ph,
            params={"source_school_id": qmu_id},
            expect=(200, 201, 409),
        )
        api.call(
            "POST",
            f"/api/v1/admin/schools/{new_school_id}/status",
            tmpl="/api/v1/admin/schools/{school_id}/status",
            headers=ph,
            params={"status": "suspended"},
        )
        api.call(
            "POST",
            f"/api/v1/admin/schools/{new_school_id}/status",
            tmpl="/api/v1/admin/schools/{school_id}/status",
            headers=ph,
            params={"status": "active"},
        )
        api.call(
            "DELETE",
            f"/api/v1/admin/schools/{new_school_id}",
            tmpl="/api/v1/admin/schools/{school_id}",
            headers=ph,
        )

    # import-pack：发送一个空/伪 zip，验证类型与内容校验路径
    api.call(
        "POST",
        "/api/v1/admin/schools/import-pack",
        headers=ph,
        data={"dry_run": "true"},
        files={"file": ("review.zip", b"PK\x03\x04", "application/zip")},
        expect=(200, 400, 422),
    )

    # ---------- users & roles ----------
    roles = _list(api.call("GET", "/api/v1/admin/users/roles/list", headers=ph))
    counselor = next((r for r in roles if r.get("code") == "counselor"), roles[0])
    api.call("GET", "/api/v1/admin/users", headers=ah, params={"page": 1, "size": 10})
    auth_user = api.call(
        "POST",
        "/api/v1/admin/users",
        headers=ah,
        json={
            "username": f"rv_auth_{suffix}",
            "password": "Review@12345",
            "name": "认证评审",
            "role_id": counselor["id"],
            "campus_id": campus_id,
        },
    ).json()
    auth_user_id = auth_user.get("id")
    if auth_user_id:
        api.call(
            "PUT",
            f"/api/v1/admin/users/{auth_user_id}",
            tmpl="/api/v1/admin/users/{user_id}",
            headers=ah,
            json={"phone": "13900003333"},
        )
        api.call(
            "POST",
            f"/api/v1/admin/users/{auth_user_id}/reset-password",
            tmpl="/api/v1/admin/users/{user_id}/reset-password",
            headers=ah,
            json={"new_password": "Review@12345"},
        )
        # 认证生命周期
        tmp_login = api.call(
            "POST",
            "/api/v1/admin/auth/login",
            json={"username": f"rv_auth_{suffix}", "password": "Review@12345"},
        ).json()
        tmp_token = tmp_login["access_token"]
        th = {"Authorization": f"Bearer {tmp_token}"}
        refreshed = api.call(
            "POST", "/api/v1/admin/auth/refresh", json={"refresh_token": tmp_login["refresh_token"]}
        ).json()
        api.call(
            "POST",
            "/api/v1/admin/auth/refresh",
            json={"refresh_token": tmp_login["refresh_token"]},
            expect=(401,),
            negative="刷新令牌重放",
        )
        new_tmp = refreshed.get("access_token", tmp_token)
        th2 = {"Authorization": f"Bearer {new_tmp}"}
        api.call(
            "POST",
            "/api/v1/admin/auth/change-password",
            headers=th2,
            json={"old_password": "Review@12345", "new_password": "Review@2026"},
        )
        relogin = api.call(
            "POST",
            "/api/v1/admin/auth/login",
            json={"username": f"rv_auth_{suffix}", "password": "Review@2026"},
        ).json()
        api.call(
            "POST",
            "/api/v1/admin/auth/logout",
            headers={"Authorization": f"Bearer {relogin['access_token']}"},
        )
        api.call(
            "GET",
            "/api/v1/admin/auth/me",
            headers={"Authorization": f"Bearer {relogin['access_token']}"},
            expect=(401,),
            negative="登出后旧令牌",
        )

    custom_role = api.call(
        "POST",
        "/api/v1/admin/users/roles/list",
        headers=ph,
        json={"code": f"rv_role_{suffix}", "name": "评审角色", "permissions": ["student:read"]},
    ).json()
    if custom_role.get("id"):
        api.call(
            "PUT",
            f"/api/v1/admin/users/roles/{custom_role['id']}",
            tmpl="/api/v1/admin/users/roles/{role_id}",
            headers=ph,
            json={"description": "评审"},
        )

    # ---------- knowledge ----------
    api.call("GET", "/api/v1/admin/knowledge/documents", headers=ah)
    api.call("GET", "/api/v1/admin/knowledge/stats", headers=ah)
    api.call("GET", "/api/v1/admin/knowledge/unresolved", headers=ah)
    doc_body = (
        f"# 评审知识库 {suffix}\n\n报到时间为 9 月 1 日，地点在体育馆。\n"
        "需要携带录取通知书、身份证和照片。\n"
    ).encode("utf-8")
    doc = api.call(
        "POST",
        "/api/v1/admin/knowledge/documents",
        headers=ah,
        data={"campus_id": campus_id, "title": f"评审文档{suffix}", "category": "guide"},
        files={"file": (f"review{suffix}.md", doc_body, "text/markdown")},
        expect=(200, 201),
    ).json()
    doc_id = doc.get("id")
    if doc_id:
        api.call(
            "GET",
            f"/api/v1/admin/knowledge/documents/{doc_id}/chunks",
            tmpl="/api/v1/admin/knowledge/documents/{doc_id}/chunks",
            headers=ah,
        )
        api.call(
            "PUT",
            f"/api/v1/admin/knowledge/documents/{doc_id}",
            tmpl="/api/v1/admin/knowledge/documents/{doc_id}",
            headers=ah,
            json={"category": "review"},
        )
        api.call(
            "POST",
            f"/api/v1/admin/knowledge/documents/{doc_id}/reindex",
            tmpl="/api/v1/admin/knowledge/documents/{doc_id}/reindex",
            headers=ah,
            expect=(200, 202),
        )
    api.call(
        "POST",
        "/api/v1/admin/knowledge/search",
        headers=ah,
        json={"query": "报到要带什么", "campus_id": campus_id, "rerank_top_n": 3},
    )
    api.call(
        "POST",
        "/api/v1/admin/knowledge/ask",
        headers=ah,
        json={"question": "报到时间和地点？", "campus_id": campus_id},
        expect=(200, 422),
    )

    # ---------- dorm ----------
    api.call("GET", "/api/v1/admin/dorm/overview", headers=ah)
    api.call("POST", "/api/v1/admin/dorm/seed", headers=ah, expect=(200, 409))
    overview = api.call("GET", "/api/v1/admin/dorm/overview", headers=ah).json()
    free_beds = _walk_free_beds(overview)
    if free_beds and temp_id:
        bed_id = free_beds[0]["id"]
        api.call(
            "POST",
            "/api/v1/admin/dorm/assign",
            headers=ah,
            json={"student_id": temp_id, "bed_id": bed_id},
        )
        api.call(
            "POST",
            f"/api/v1/admin/dorm/beds/{bed_id}/release",
            tmpl="/api/v1/admin/dorm/beds/{bed_id}/release",
            headers=ah,
        )

    # ---------- student auth & profile ----------
    # 激活主学生（QZTC），以便后续流程
    main_activated = False
    if main_id:
        api.call(
            "POST",
            f"/api/v1/admin/students/{main_id}/reset-activation",
            tmpl="/api/v1/admin/students/{student_id}/reset-activation",
            headers=ah,
        )
    activate = api.call(
        "POST",
        "/api/v1/student/auth/activate",
        json={
            "school_id": qmu_id,
            "student_no": main_no,
            "name": "陈知遥" if main_no == "202601Q001" else "评审学生",
            "id_card_last6": "095611" if main_no == "202601Q001" else "011234",
            "password": "Review@2026",
            "consent": True,
        },
        expect=(200, 400, 409, 422),
    )
    if activate.status_code == 200:
        main_activated = True
    student_login = api.call(
        "POST",
        "/api/v1/student/auth/login",
        json={
            "school_id": qmu_id,
            "student_no": main_no,
            "password": "Review@2026" if main_activated else "01Q001Qm",
            "consent": True,
        },
        expect=(200, 401),
    )
    if student_login.status_code != 200:
        print("student login failed:", student_login.text[:200])
        write_reports()
        return
    student_token = student_login.json()["access_token"]
    sh = {"Authorization": f"Bearer {student_token}"}
    api.call("GET", "/api/v1/student/auth/me", headers=sh)
    refreshed_student = api.call(
        "POST",
        "/api/v1/student/auth/refresh",
        json={"refresh_token": student_login.json()["refresh_token"]},
    ).json()
    sh = {"Authorization": f"Bearer {refreshed_student.get('access_token', student_token)}"}
    api.call("POST", "/api/v1/student/auth/consent", headers=sh)

    # 临时学生：改密/登出
    if temp_id:
        api.call(
            "POST",
            f"/api/v1/admin/students/{temp_id}/reset-activation",
            tmpl="/api/v1/admin/students/{student_id}/reset-activation",
            headers=ah,
            expect=(200, 422),
        )
        temp_activate = api.call(
            "POST",
            "/api/v1/student/auth/activate",
            json={
                "school_id": qmu_id,
                "student_no": temp_no,
                "name": "评审学生",
                "id_card_last6": "011234",
                "password": "Temp@2026",
                "consent": True,
            },
            expect=(200, 400, 409, 422),
        )
        if temp_activate.status_code == 200:
            tl = api.call(
                "POST",
                "/api/v1/student/auth/login",
                json={"school_id": qmu_id, "student_no": temp_no, "password": "Temp@2026", "consent": True},
            ).json()
            tsh = {"Authorization": f"Bearer {tl['access_token']}"}
            api.call(
                "POST",
                "/api/v1/student/auth/change-password",
                headers=tsh,
                json={"old_password": "Temp@2026", "new_password": "Temp@2026new"},
            )
            relogin_t = api.call(
                "POST",
                "/api/v1/student/auth/login",
                json={"school_id": qmu_id, "student_no": temp_no, "password": "Temp@2026new", "consent": True},
            ).json()
            api.call(
                "POST",
                "/api/v1/student/auth/logout",
                headers={"Authorization": f"Bearer {relogin_t['access_token']}"},
            )

    # ---------- student flow / materials ----------
    flow = _json(api.call("GET", "/api/v1/student/flow", headers=sh))
    nodes = flow.get("items", [])
    material_node = next((n for n in nodes if n.get("code") == "material"), None)
    verify_node = next((n for n in nodes if n.get("node_type") == "verify"), None)
    form_node = next((n for n in nodes if n.get("node_type") == "form" and n.get("can_submit")), None)
    if nodes:
        node_id = nodes[0]["node_id"]
        api.call(
            "GET",
            f"/api/v1/student/flow/{node_id}",
            tmpl="/api/v1/student/flow/{node_id}",
            headers=sh,
        )
        api.call(
            "GET",
            f"/api/v1/student/flow/{node_id}/materials",
            tmpl="/api/v1/student/flow/{node_id}/materials",
            headers=sh,
        )
    material_id = None
    if material_node:
        png = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
            "890000000d49444154789c6360000002000100ffff03000006000557bfabd400"
            "00000049454e44ae426082"
        )
        for item in material_node.get("required_materials", [])[:2]:
            uploaded = api.call(
                "POST",
                f"/api/v1/student/flow/{material_node['node_id']}/materials",
                tmpl="/api/v1/student/flow/{node_id}/materials",
                headers=sh,
                data={"material_key": item["key"], "label": item["label"]},
                files={"file": (f"{item['key']}.png", png, "image/png")},
                expect=(200, 201, 409, 422),
            )
            if uploaded.status_code in (200, 201):
                material_id = uploaded.json().get("id", material_id)
        api.call(
            "POST",
            f"/api/v1/student/flow/{material_node['node_id']}/submit",
            tmpl="/api/v1/student/flow/{node_id}/submit",
            headers=sh,
            json={"form_data": {}},
            expect=(200, 422),
        )
    if material_id:
        api.call(
            "GET",
            f"/api/v1/files/material/{material_id}",
            tmpl="/api/v1/files/material/{material_id}",
            headers=sh,
        )
        api.call(
            "DELETE",
            f"/api/v1/student/flow/materials/{material_id}",
            tmpl="/api/v1/student/flow/materials/{material_id}",
            headers=sh,
            expect=(200, 404, 409),
        )
    if form_node:
        api.call(
            "POST",
            f"/api/v1/student/flow/{form_node['node_id']}/submit",
            tmpl="/api/v1/student/flow/{node_id}/submit",
            headers=sh,
            json={"form_data": {"phone": "13900004444"}},
            expect=(200, 422),
        )

    # pending reviews + material/node review
    pending = _json(api.call("GET", "/api/v1/admin/students/pending/reviews", headers=ah))
    mats = pending.get("materials", [])
    for item in mats[:2]:
        mid = item.get("material_id") or item.get("id")
        if mid:
            api.call(
                "POST",
                f"/api/v1/admin/students/materials/{mid}/review",
                tmpl="/api/v1/admin/students/materials/{material_id}/review",
                headers=ah,
                json={"status": "approved", "comment": "评审通过"},
            )
    pending_nodes = pending.get("nodes", [])
    if main_id:
        row = pending_nodes[0] if pending_nodes else (material_node or {})
        node_for_review = row.get("node_id")
        if node_for_review:
            api.call(
                "POST",
                f"/api/v1/admin/students/{main_id}/nodes/{node_for_review}/review",
                tmpl="/api/v1/admin/students/{student_id}/nodes/{node_id}/review",
                headers=ah,
                json={"status": "verified", "reason": ""},
                expect=(200, 409, 422),
            )

    # ---------- checkin ----------
    card = _json(api.call("GET", "/api/v1/student/checkin/qr", headers=sh))
    resolved = api.call(
        "POST", "/api/v1/admin/checkin/resolve", headers=ah, json={"student_no": main_no}
    )
    body = _json(resolved)
    confirm_nodes = body.get("nodes", [])
    target = next((n for n in confirm_nodes if n.get("can_confirm")), None)
    if target and card.get("token"):
        api.call(
            "POST",
            "/api/v1/admin/checkin/confirm",
            headers=ah,
            json={
                "student_id": body.get("student", {}).get("id", main_id),
                "node_id": target["node_id"],
                "method": "qr",
                "token": card["token"],
            },
        )
        api.call(
            "POST",
            "/api/v1/admin/checkin/confirm",
            headers=ah,
            json={
                "student_id": body.get("student", {}).get("id", main_id),
                "node_id": target["node_id"],
                "method": "qr",
                "token": card["token"],
            },
            expect=(422,),
            negative="报到码重放",
        )
    if not target and verify_node and main_id:
        api.call(
            "POST",
            "/api/v1/admin/checkin/confirm",
            headers=ah,
            json={
                "student_id": main_id,
                "node_id": verify_node["node_id"],
                "method": "manual",
            },
            expect=(200, 422),
        )
    api.call("GET", "/api/v1/admin/checkin/roster", headers=ah)
    api.call("GET", "/api/v1/admin/checkin/board", headers=ah)
    api.call("GET", "/api/v1/admin/checkin/metrics/live", headers=ah)

    # ---------- appointments ----------
    if verify_node:
        slots_resp = api.call(
            "GET",
            "/api/v1/student/appointments/slots",
            headers=sh,
            params={"node_id": verify_node["node_id"]},
        )
        slot_rows = _list(slots_resp)
        available = next((s for s in slot_rows if s.get("available")), None)
        slot = (
            datetime.fromisoformat(available["slot_start"])
            if available
            else datetime.now(UTC) + timedelta(minutes=30)
        )
        booked = api.call(
            "POST",
            "/api/v1/student/appointments",
            headers=sh,
            json={"node_id": verify_node["node_id"], "slot_start": slot.isoformat()},
            expect=(200, 201, 400, 409, 422),
        )
        api.call("GET", "/api/v1/student/appointments", headers=sh)
        queue = [
            row
            for row in _list(api.call("GET", "/api/v1/admin/appointments", headers=ah))
            if row.get("status") == "booked"
        ]
        if queue:
            aid = queue[0]["id"]
            api.call(
                "POST",
                f"/api/v1/admin/appointments/{aid}/call",
                tmpl="/api/v1/admin/appointments/{appointment_id}/call",
                headers=ah,
                expect=(200, 409, 422),
            )
            api.call(
                "POST",
                f"/api/v1/admin/appointments/{aid}/finish",
                tmpl="/api/v1/admin/appointments/{appointment_id}/finish",
                headers=ah,
                expect=(200, 409),
            )

    # ---------- requests / arrival / supply ----------
    req = api.call(
        "POST",
        "/api/v1/student/requests",
        headers=sh,
        json={"request_type": "green_channel", "form_data": {"reason": "评审"}},
        expect=(200, 201, 409, 422),
    )
    api.call("GET", "/api/v1/student/requests", headers=sh)
    api.call("GET", "/api/v1/student/requests/arrival", headers=sh)
    api.call(
        "POST",
        "/api/v1/student/requests/arrival",
        headers=sh,
        json={
            "arrive_at": (datetime.now() + timedelta(days=1)).isoformat(),
            "transport_type": "train",
            "transport_no": "G1234",
            "station": "泉州站",
            "need_pickup": True,
        },
        expect=(200, 201, 422),
    )
    api.call("GET", "/api/v1/student/requests/supply", headers=sh)
    api.call(
        "POST",
        "/api/v1/student/requests/supply",
        headers=sh,
        json={"item_type": "uniform", "size": "L", "qty": 1},
        expect=(200, 201, 422),
    )
    api.call("GET", "/api/v1/student/requests/unread-hint", headers=sh)
    admin_reqs = _list(api.call("GET", "/api/v1/admin/requests", headers=ah))
    if admin_reqs:
        rid = admin_reqs[0]["id"]
        api.call(
            "POST",
            f"/api/v1/admin/requests/{rid}/review",
            tmpl="/api/v1/admin/requests/{request_id}/review",
            headers=ah,
            json={"status": "approved", "comment": "评审通过"},
            expect=(200, 409),
        )
    api.call("GET", "/api/v1/admin/requests/arrivals", headers=ah)
    api.call("GET", "/api/v1/admin/requests/arrivals/export", headers=ah)
    api.call("GET", "/api/v1/admin/requests/supplies", headers=ah)

    # ---------- messages ----------
    msg = api.call(
        "POST",
        "/api/v1/admin/messages",
        headers=ah,
        json={"title": f"评审消息{suffix}", "body": "请按时报到", "audience": "all"},
    ).json()
    api.call("GET", "/api/v1/admin/messages", headers=ah, params={"page": 1, "size": 10})
    api.call("POST", "/api/v1/admin/messages/remind", headers=ah)
    student_msgs = _list(api.call("GET", "/api/v1/student/messages", headers=sh))
    api.call("GET", "/api/v1/student/messages/unread", headers=sh)
    if student_msgs:
        mid = student_msgs[0]["id"]
        api.call(
            "POST",
            f"/api/v1/student/messages/{mid}/read",
            tmpl="/api/v1/student/messages/{message_id}/read",
            headers=sh,
        )

    # ---------- student chat ----------
    api.call("GET", "/api/v1/student/chat/presets", headers=sh)
    api.call("GET", "/api/v1/student/chat/suggestions", headers=sh)
    sse = api.stream(
        "/api/v1/student/chat/stream",
        headers=sh,
        json={"question": "报到时间和地点？"},
    )
    session_id = ""
    for line in sse.splitlines():
        if line.startswith("data:") and '"session_id"' in line:
            try:
                session_id = json.loads(line[5:].strip()).get("session_id", "")
            except Exception:
                pass
    api.call("GET", "/api/v1/student/chat/sessions", headers=sh)
    chat_message_id = None
    if session_id:
        messages = _list(
            api.call(
                "GET",
                f"/api/v1/student/chat/sessions/{session_id}/messages",
                tmpl="/api/v1/student/chat/sessions/{session_id}/messages",
                headers=sh,
            )
        )
        if messages:
            chat_message_id = messages[-1]["id"]
            api.call(
                "POST",
                f"/api/v1/student/chat/messages/{chat_message_id}/feedback",
                tmpl="/api/v1/student/chat/messages/{message_id}/feedback",
                headers=sh,
                json={"feedback": -1},
            )
        api.call(
            "DELETE",
            f"/api/v1/student/chat/sessions/{session_id}",
            tmpl="/api/v1/student/chat/sessions/{session_id}",
            headers=sh,
        )

    # ---------- student map / notice / profile ----------
    api.call("GET", "/api/v1/student/home", headers=sh)
    api.call("GET", "/api/v1/student/map", headers=sh)
    student_points = _json(api.call("GET", "/api/v1/student/map", headers=sh)).get("points", [])
    if student_points:
        api.call(
            "GET",
            "/api/v1/student/map/route-to",
            headers=sh,
            params={"target_point_id": student_points[0]["id"]},
            expect=(200, 404),
        )
    api.call("GET", "/api/v1/student/notice/list", headers=sh)
    api.call("GET", "/api/v1/student/notice/faqs/list", headers=sh)
    if notice.get("id"):
        api.call(
            "GET",
            f"/api/v1/student/notice/{notice['id']}",
            tmpl="/api/v1/student/notice/{notice_id}",
            headers=sh,
            expect=(200, 404),
        )
    api.call("GET", "/api/v1/student/profile", headers=sh)
    api.call(
        "PUT",
        "/api/v1/student/profile",
        headers=sh,
        json={"phone": "13900005555", "emergency_contact": "家长"},
    )

    # ---------- dorm student ----------
    options = _json(api.call("GET", "/api/v1/student/dorm/options", headers=sh))
    beds = _walk_free_beds(options)
    if beds:
        bed_id = beds[0]["id"]
        locked = api.call(
            "POST",
            f"/api/v1/student/dorm/beds/{bed_id}/lock",
            tmpl="/api/v1/student/dorm/beds/{bed_id}/lock",
            headers=sh,
            expect=(200, 409),
        )
        if locked.status_code == 200:
            api.call(
                "POST",
                f"/api/v1/student/dorm/beds/{bed_id}/confirm",
                tmpl="/api/v1/student/dorm/beds/{bed_id}/confirm",
                headers=sh,
                expect=(200, 409, 422),
            )

    # ---------- admin system ----------
    api.call("GET", "/api/v1/admin/system/audit-logs", headers=ah, params={"page": 1, "size": 10})
    api.call("GET", "/api/v1/admin/system/chat-messages", headers=ah, params={"page": 1, "size": 10})
    api.call("GET", "/api/v1/admin/system/dashboard", headers=ah)
    api.call("GET", "/api/v1/admin/system/info", headers=ah)
    if chat_message_id:
        api.call(
            "POST",
            f"/api/v1/admin/system/chat-messages/{chat_message_id}/feedback",
            tmpl="/api/v1/admin/system/chat-messages/{message_id}/feedback",
            headers=ah,
            params={"feedback": -1},
            expect=(200, 404),
        )
    api.call("GET", "/api/v1/admin/knowledge/unresolved", headers=ah)
    if chat_message_id:
        api.call(
            "POST",
            f"/api/v1/admin/knowledge/unresolved/{chat_message_id}/resolve",
            tmpl="/api/v1/admin/knowledge/unresolved/{message_id}/resolve",
            headers=ah,
            json={"action": "faq", "question": "报到时间", "answer": "9 月 1 日"},
            expect=(200, 404),
        )

    # ---------- reports ----------
    api.call("GET", "/api/v1/admin/reports/overview", headers=ah)
    api.call("GET", "/api/v1/admin/reports/at-risk", headers=ah)
    api.call("GET", "/api/v1/admin/reports/export", headers=ah)

    # ---------- cleanup ----------
    if notice.get("id"):
        api.call(
            "DELETE",
            f"/api/v1/admin/notice/notices/{notice['id']}",
            tmpl="/api/v1/admin/notice/notices/{notice_id}",
            headers=ah,
        )
    if doc_id:
        api.call(
            "DELETE",
            f"/api/v1/admin/knowledge/documents/{doc_id}",
            tmpl="/api/v1/admin/knowledge/documents/{doc_id}",
            headers=ah,
        )
    if new_dorm.get("id"):
        api.call(
            "DELETE",
            f"/api/v1/admin/school/dorms/{new_dorm['id']}",
            tmpl="/api/v1/admin/school/dorms/{item_id}",
            headers=ah,
            expect=(200, 409),
        )
    if temp_id:
        api.call(
            "DELETE",
            f"/api/v1/admin/students/{temp_id}",
            tmpl="/api/v1/admin/students/{student_id}",
            headers=ah,
        )
    if auth_user_id:
        api.call(
            "DELETE",
            f"/api/v1/admin/users/{auth_user_id}",
            tmpl="/api/v1/admin/users/{user_id}",
            headers=ah,
        )


def write_reports() -> None:
    spec = json.loads((RESULTS / "openapi.json").read_text(encoding="utf-8"))
    ops: set[tuple[str, str]] = set()
    for path, item in spec.get("paths", {}).items():
        for method in METHODS:
            if method in item:
                ops.add((method.upper(), path))
    missing = sorted(ops - HITS)
    extra = sorted(HITS - ops)

    coverage = {
        "total": len(ops),
        "covered": len(ops & HITS),
        "coverage_rate": round(len(ops & HITS) / len(ops) * 100, 2) if ops else 0,
        "missing": [{"method": m, "path": p} for m, p in missing],
        "unknown_hits": [{"method": m, "path": p} for m, p in extra],
        "failures": FAILS,
        "skipped": SKIPS,
    }
    (RESULTS / "api-coverage.json").write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# API 全链路覆盖",
        "",
        f"- OpenAPI 业务操作：**{len(ops)}**",
        f"- 已调用：**{len(ops & HITS)}**（{coverage['coverage_rate']}%）",
        f"- 失败断言：**{len(FAILS)}**",
        "",
    ]
    if missing:
        lines += ["## 未覆盖路由", "", "| 方法 | 路径 |", "| --- | --- |"]
        lines += [f"| {m} | `{p}` |" for m, p in missing]
    else:
        lines += ["## 未覆盖路由", "", "无。"]
    if FAILS:
        lines += ["", "## 失败明细", "", "| 方法 | 路径 | 状态 | 期望 | 响应 |", "| --- | --- | --- | --- | --- |"]
        for item in FAILS:
            body = str(item["body"]).replace("|", "/").replace("\n", " ")[:180]
            lines.append(
                f"| {item['method']} | `{item['path']}` | {item['status']} | "
                f"{item['expect']} | {body} |"
            )
    for note in SKIPS:
        lines.append(f"\n> SKIP: {note}")
    (RESULTS / "api-coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(
        f"coverage {len(ops & HITS)}/{len(ops)} ({coverage['coverage_rate']}%), "
        f"failures={len(FAILS)}, missing={len(missing)}"
    )


if __name__ == "__main__":
    raise SystemExit(main())
