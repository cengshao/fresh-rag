"""端到端全流程验收：平台建校 + 新生报到。

隔离原则：
- 数据库、上传目录、日志目录全部落在临时目录，不触碰 backend/data 与 uploads；
- 通过 httpx ASGITransport 走真实 HTTP 路由与依赖，不直接调用服务层；
- 运行结束后打印每一步的 PASS/FAIL，失败时保留临时目录便于排查。

覆盖链路：
1. 平台超管首登改密 -> 新建学校（模板初始化 + 首任管理员）
2. 校管首登改密 -> 发布并启用流程
3. 导入新生名单（预检 + 正式导入，绑定流程模板）
4. 新生激活 -> 信息确认 -> 选床/确认 -> 宿舍环节
5. 上传材料 -> 管理员审核 -> 环节自动核验
6. 配置收费项 -> 查询应缴 -> 下单 -> 模拟支付
7. 电子报到码 -> 现场扫码核验 -> 报到完成
8. 管理端/平台端数据核对 + 基础越权负向断言
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="fresh_fullflow_"))
os.environ.update(
    {
        "DATABASE_URL": f"sqlite+aiosqlite:///{(TMP / 'e2e.db').as_posix()}",
        "UPLOAD_DIR": str(TMP / "uploads"),
        "LOG_DIR": str(TMP / "logs"),
        "SECRET_KEY": "fullflow-only-secret-key-0123456789abcdef0123456789",
        "LLM_PROVIDER": "mock",
        "RATE_LIMIT_ENABLED": "false",
        "STUDENT_REQUIRE_ACTIVATION": "true",
        "ENFORCE_PASSWORD_CHANGE": "true",
        "SEED_ON_STARTUP": "true",
        "DEFAULT_ADMIN_PASSWORD": "InitAdmin@2026",
        "ENV": "dev",
        "SCHEMA_MODE": "dev-auto",
    }
)
sys.path.insert(0, str(BACKEND))

import httpx  # noqa: E402

from app.db.init_db import init_db  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402

PLATFORM_INITIAL_PWD = "InitAdmin@2026"
PLATFORM_NEW_PWD = "PlatformAdmin@2026"
SCHOOL_CODE = f"E2E{int(time.time()) % 100000}"
ADMIN_USER = f"e2e_admin_{int(time.time()) % 100000}"
ADMIN_INITIAL_PWD = "E2eAdmin@2026"
ADMIN_NEW_PWD = "E2eAdminNew@2026"
STUDENT_NO = "E2E2026001"
STUDENT_NAME = "端到端测试生"
STUDENT_ID_CARD = "320102200801010011"
STUDENT_ID_LAST6 = STUDENT_ID_CARD[-6:]
STUDENT_PWD = "Student@2026"
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

STEPS: list[dict[str, Any]] = []


class FlowError(RuntimeError):
    pass


def record(name: str, ok: bool, detail: str = "") -> None:
    STEPS.append({"step": name, "ok": ok, "detail": detail, "ts": time.time()})
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  |  {detail}" if detail else ""))


def expect(name: str, res: httpx.Response, status: int | tuple[int, ...], detail: str = "") -> Any:
    allowed = (status,) if isinstance(status, int) else status
    ok = res.status_code in allowed
    body = _body(res)
    record(name, ok, f"HTTP {res.status_code} {detail}".strip())
    if not ok:
        raise FlowError(f"{name} 期望 {allowed}，实际 {res.status_code}\n{body}")
    return body


def _body(res: httpx.Response) -> Any:
    try:
        return res.json()
    except Exception:
        return res.text[:800]


async def api(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    token: str = "",
    school: str = "",
    **kwargs: Any,
) -> httpx.Response:
    headers = dict(kwargs.pop("headers", {}) or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if school:
        headers["X-School-Id"] = school
    return await client.request(method, path, headers=headers, **kwargs)


async def login(client: httpx.AsyncClient, path: str, username: str, password: str) -> dict:
    res = await api(client, "POST", path, json={"username": username, "password": password})
    body = expect(f"登录 {username}", res, 200)
    return body


async def change_admin_password(
    client: httpx.AsyncClient, token: str, old: str, new: str
) -> None:
    res = await api(
        client,
        "POST",
        "/api/v1/admin/auth/change-password",
        token=token,
        json={"old_password": old, "new_password": new},
    )
    expect("管理员首次改密", res, 200)


def student_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["学号", "姓名", "性别", "身份证号", "手机号", "院系", "专业", "班级", "宿舍楼", "房间号", "床位号", "生源地"]
    )
    writer.writerow(
        [
            STUDENT_NO,
            STUDENT_NAME,
            "男",
            STUDENT_ID_CARD,
            "13800000001",
            "计算机学院",
            "计算机科学与技术",
            "计算机2601班",
            "",
            "",
            "",
            "江苏南京",
        ]
    )
    return buf.getvalue().encode("utf-8-sig")


async def main() -> int:
    await init_db()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://e2e", timeout=60, follow_redirects=False
        ) as client:
            # ---------- 1. 平台超管 ----------
            health = await api(client, "GET", "/healthz")
            expect("健康检查", health, 200)

            body = await login(client, "/api/v1/admin/auth/login", "admin", PLATFORM_INITIAL_PWD)
            platform_token = body["access_token"]
            record("平台超管首登返回强制改密标记", body.get("must_change_password") is True, str(body.get("must_change_password")))
            await change_admin_password(client, platform_token, PLATFORM_INITIAL_PWD, PLATFORM_NEW_PWD)
            body = await login(client, "/api/v1/admin/auth/login", "admin", PLATFORM_NEW_PWD)
            platform_token = body["access_token"]

            # ---------- 2. 新建学校 ----------
            payload = {
                "name": "端到端测试大学",
                "code": SCHOOL_CODE,
                "short_name": "E2E大学",
                "intro": "自动化全流程验收临时学校",
                "theme_color": "#1E5EFF",
                "hotline": "025-8888 0000",
                "campuses": [{"name": "主校区", "address": "测试路 1 号"}],
                "init_mode": "template",
                "template_key": "comprehensive",
                "admin": {
                    "username": ADMIN_USER,
                    "password": ADMIN_INITIAL_PWD,
                    "name": "E2E 校管",
                    "phone": "13700000001",
                },
            }
            created = await api(client, "POST", "/api/v1/admin/schools", token=platform_token, json=payload)
            record("新建学校", created.status_code == 200, f"HTTP {created.status_code}")
            if created.status_code != 200:
                raise FlowError(created.text)
            created_body = created.json()
            school_id = created_body["school_id"]
            campus_id = created_body["campus_id"]
            record(
                "模板初始化统计",
                created_body.get("stats", {}).get("flow_nodes") == 6,
                json.dumps(created_body.get("stats", {}), ensure_ascii=False),
            )

            schools = await api(client, "GET", "/api/v1/admin/schools", token=platform_token)
            school_rows = expect("平台学校列表可见新校", schools, 200)
            record(
                "学校列表包含新校",
                any(row.get("code") == SCHOOL_CODE for row in school_rows),
                SCHOOL_CODE,
            )

            # ---------- 3. 校管首登改密 ----------
            body = await login(client, "/api/v1/admin/auth/login", ADMIN_USER, ADMIN_INITIAL_PWD)
            school_token = body["access_token"]
            record("校管首登返回强制改密标记", body.get("must_change_password") is True)
            await change_admin_password(client, school_token, ADMIN_INITIAL_PWD, ADMIN_NEW_PWD)
            body = await login(client, "/api/v1/admin/auth/login", ADMIN_USER, ADMIN_NEW_PWD)
            school_token = body["access_token"]

            school_info = await api(
                client, "GET", "/api/v1/admin/school", token=school_token, school=school_id
            )
            info = expect("校管读取本校信息", school_info, 200)
            record("本校名称正确", info.get("name") == "端到端测试大学", str(info.get("name")))

            denied = await api(client, "GET", "/api/v1/admin/schools", token=school_token)
            expect("校管不能访问平台学校列表", denied, 403)

            # ---------- 4. 发布并启用流程 ----------
            templates = await api(
                client,
                "GET",
                "/api/v1/admin/flow/templates",
                token=school_token,
                school=school_id,
                params={"campus_id": campus_id},
            )
            tpl_page = expect("读取流程模板", templates, 200)
            tpl = next((x for x in tpl_page.get("items", []) if x.get("code") == "freshman-default"), None)
            record("模板生成成功", tpl is not None)
            if tpl is None:
                raise FlowError(f"未找到 freshman-default 模板: {tpl_page}")
            template_id = tpl["id"]

            detail = await api(
                client,
                "GET",
                f"/api/v1/admin/flow/templates/{template_id}",
                token=school_token,
                school=school_id,
            )
            tpl_detail = expect("读取模板节点", detail, 200)
            nodes = {n["code"]: n for n in tpl_detail.get("nodes", [])}
            record("模板节点数为 6", len(nodes) == 6, str(sorted(nodes)))
            for code in ("info", "material", "dorm", "payment", "verify", "finish"):
                record(f"模板包含节点 {code}", code in nodes)

            pub = await api(
                client,
                "POST",
                f"/api/v1/admin/flow/templates/{template_id}/publish",
                token=school_token,
                school=school_id,
            )
            expect("发布流程", pub, 200)
            act = await api(
                client,
                "POST",
                f"/api/v1/admin/flow/templates/{template_id}/activate",
                token=school_token,
                school=school_id,
            )
            expect("启用流程", act, 200)

            # ---------- 5. 导入新生 ----------
            files = {"file": ("students.csv", student_csv(), "text/csv")}
            data = {"campus_id": campus_id, "template_id": template_id}
            preview = await api(
                client,
                "POST",
                "/api/v1/admin/students/import/preview",
                token=school_token,
                school=school_id,
                data=data,
                files=files,
            )
            preview_body = expect("名单预检", preview, 200)
            record("预检新增 1 人", preview_body.get("created") == 1, json.dumps(preview_body, ensure_ascii=False))

            files = {"file": ("students.csv", student_csv(), "text/csv")}
            imported = await api(
                client,
                "POST",
                "/api/v1/admin/students/import",
                token=school_token,
                school=school_id,
                data=data,
                files=files,
            )
            import_body = expect("名单正式导入", imported, 200)
            record("导入新增 1 人", import_body.get("created") == 1, json.dumps(import_body, ensure_ascii=False))

            # ---------- 6. 新生激活 ----------
            activate = await api(
                client,
                "POST",
                "/api/v1/student/auth/activate",
                json={
                    "school_id": school_id,
                    "student_no": STUDENT_NO,
                    "name": STUDENT_NAME,
                    "id_card_last6": STUDENT_ID_LAST6,
                    "password": STUDENT_PWD,
                    "consent": True,
                },
            )
            act_body = expect("新生激活", activate, 200)
            student_token = act_body["access_token"]

            me = await api(client, "GET", "/api/v1/student/auth/me", token=student_token)
            me_body = expect("读取新生信息", me, 200)
            student_id = me_body["id"]
            record("新生学号正确", me_body.get("student_no") == STUDENT_NO, str(me_body.get("student_no")))
            record("激活后不再强制改密", me_body.get("must_change_password") is False)

            # ---------- 7. 信息确认（含必填校验） ----------
            flow = await api(client, "GET", "/api/v1/student/flow", token=student_token)
            flow_body = expect("读取报到流程", flow, 200)
            items = {i["code"]: i for i in flow_body.get("items", [])}
            record("学生流程有 6 个环节", len(items) == 6, str(sorted(items)))
            record("首环节可提交", items["info"].get("can_submit") is True, str(items["info"].get("can_submit")))

            bad = await api(
                client,
                "POST",
                f"/api/v1/student/flow/{items['info']['node_id']}/submit",
                token=student_token,
                json={"form_data": {}, "remark": ""},
            )
            expect("信息确认缺必填应 422", bad, 422)

            good = await api(
                client,
                "POST",
                f"/api/v1/student/flow/{items['info']['node_id']}/submit",
                token=student_token,
                json={
                    "form_data": {
                        "name": STUDENT_NAME,
                        "phone": "13800000001",
                        "emergency_contact": "测试家长",
                        "emergency_phone": "13900000001",
                    },
                    "remark": "自动化验收",
                },
            )
            info_done = expect("提交信息确认", good, 200)
            info_item = next(i for i in info_done["items"] if i["code"] == "info")
            record("信息确认已完成", info_item["status"] == "completed", info_item["status"])

            # ---------- 8. 选床 ----------
            dorm = await api(
                client,
                "POST",
                "/api/v1/admin/school/dorms",
                token=school_token,
                school=school_id,
                json={
                    "campus_id": campus_id,
                    "name": "E2E 苑",
                    "code": "E2E",
                    "gender": "不限",
                    "floors": 1,
                    "rooms": 1,
                    "capacity": 4,
                },
            )
            dorm_body = expect("创建宿舍楼", dorm, (200, 201))
            record("宿舍楼创建成功", bool(dorm_body.get("id")), str(dorm_body.get("name")))

            seeded = await api(
                client, "POST", "/api/v1/admin/dorm/seed", token=school_token, school=school_id
            )
            seed_body = expect("生成房间床位", seeded, 200)
            record("生成床位数 > 0", int(seed_body.get("created") or 0) > 0, json.dumps(seed_body, ensure_ascii=False))

            options = await api(client, "GET", "/api/v1/student/dorm/options", token=student_token)
            opt_body = expect("读取可选床位", options, 200)
            record("选床已解锁", opt_body.get("locked") is False, str(opt_body.get("lock_reason")))
            bed = None
            for building in opt_body.get("buildings", []):
                for room in building.get("rooms", []):
                    bed = next((b for b in room.get("beds", []) if b.get("selectable")), None)
                    if bed:
                        break
                if bed:
                    break
            record("存在可选床位", bed is not None)
            if bed is None:
                raise FlowError(f"没有可选床位: {json.dumps(opt_body, ensure_ascii=False)[:1200]}")

            locked = await api(
                client, "POST", f"/api/v1/student/dorm/beds/{bed['id']}/lock", token=student_token
            )
            lock_body = expect("锁定床位", locked, 200)
            record("锁定时长 15 分钟", lock_body.get("expires_in") == 900, str(lock_body.get("expires_in")))

            confirmed = await api(
                client, "POST", f"/api/v1/student/dorm/beds/{bed['id']}/confirm", token=student_token
            )
            bed_body = expect("确认入住", confirmed, 200)
            record("床位确认成功", bool(bed_body.get("bed_no")), json.dumps(bed_body, ensure_ascii=False))

            dorm_submit = await api(
                client,
                "POST",
                f"/api/v1/student/flow/{items['dorm']['node_id']}/submit",
                token=student_token,
                json={
                    "form_data": {
                        "room_no": bed_body.get("room_no", ""),
                        "arrival_time": "2026-09-01 09:00",
                    },
                    "remark": "",
                },
            )
            dorm_done = expect("提交宿舍环节", dorm_submit, 200)
            dorm_item = next(i for i in dorm_done["items"] if i["code"] == "dorm")
            record("宿舍环节已完成", dorm_item["status"] == "completed", dorm_item["status"])

            # ---------- 9. 材料上传与审核 ----------
            material_ids: list[str] = []
            for key, label in (("admission", "录取通知书"), ("id_card", "身份证正反面")):
                uploaded = await api(
                    client,
                    "POST",
                    f"/api/v1/student/flow/{items['material']['node_id']}/materials",
                    token=student_token,
                    data={"material_key": key, "label": label},
                    files={"file": (f"{key}.png", TINY_PNG, "image/png")},
                )
                mat = expect(f"上传材料 {label}", uploaded, 200)
                material_ids.append(mat["id"])
                record(f"材料 {label} 状态 pending", mat.get("status") == "pending", str(mat.get("status")))

            submitted = await api(
                client,
                "POST",
                f"/api/v1/student/flow/{items['material']['node_id']}/submit",
                token=student_token,
                json={"form_data": {}, "remark": ""},
            )
            mat_flow = expect("提交材料环节", submitted, 200)
            mat_item = next(i for i in mat_flow["items"] if i["code"] == "material")
            record("材料环节待核验", mat_item["status"] == "submitted", mat_item["status"])

            for idx, material_id in enumerate(material_ids, start=1):
                reviewed = await api(
                    client,
                    "POST",
                    f"/api/v1/admin/students/materials/{material_id}/review",
                    token=school_token,
                    school=school_id,
                    json={"status": "approved", "comment": "自动化验收通过"},
                )
                mat_after = expect(f"审核材料 {idx}", reviewed, 200)
                record(f"材料 {idx} 已通过", mat_after.get("status") == "approved", str(mat_after.get("status")))

            flow_after_mat = await api(client, "GET", "/api/v1/student/flow", token=student_token)
            fam = expect("材料审核后读取流程", flow_after_mat, 200)
            mat_item2 = next(i for i in fam["items"] if i["code"] == "material")
            record("材料环节自动核验通过", mat_item2["status"] == "verified", mat_item2["status"])

            # ---------- 10. 缴费 ----------
            fees = await api(
                client,
                "PUT",
                f"/api/v1/admin/payments/fees/{items['payment']['node_id']}",
                token=school_token,
                school=school_id,
                json={"items": [{"name": "学费", "amount_fen": 12000, "sort_order": 1}]},
            )
            fee_body = expect("配置收费项", fees, 200)
            record("收费项 1 条", len(fee_body) == 1, str(len(fee_body)))

            quote = await api(
                client,
                "GET",
                "/api/v1/student/payment/quote",
                token=student_token,
                params={"node_id": items["payment"]["node_id"]},
            )
            quote_body = expect("查询应缴金额", quote, 200)
            record("应缴 12000 分", quote_body.get("amount_fen") == 12000, str(quote_body.get("amount_fen")))

            blocked_submit = await api(
                client,
                "POST",
                f"/api/v1/student/flow/{items['payment']['node_id']}/submit",
                token=student_token,
                json={"form_data": {}, "remark": ""},
            )
            # 期望 422：有收费项的缴费节点只能由支付回调推进。
            # 若返回 200，说明 node_amount_fen() 只看节点 config、没看 FeeItem，
            # 学生可手动提交完成缴费节点，属于支付绕过缺陷；记录后继续跑后续链路。
            if blocked_submit.status_code == 422:
                record("有收费项的缴费节点不能手动提交", True, "HTTP 422")
                after_block = await api(client, "GET", "/api/v1/student/flow", token=student_token)
                after_body = after_block.json()
                after_pay = next(
                    (i for i in after_body.get("items", []) if i["code"] == "payment"), None
                )
                record(
                    "被拦截后缴费节点仍为未办理",
                    bool(after_pay and after_pay.get("status") == "pending"),
                    str(after_pay.get("status") if after_pay else "missing"),
                )
            elif blocked_submit.status_code == 200:
                record(
                    "有收费项的缴费节点不能手动提交",
                    False,
                    "HTTP 200：节点被手动完成，存在绕过支付风险",
                )
                manual_flow = await api(client, "GET", "/api/v1/student/flow", token=student_token)
                manual_body = manual_flow.json()
                manual_pay = next(
                    (i for i in manual_body.get("items", []) if i["code"] == "payment"), None
                )
                record(
                    "未支付但缴费节点已完成",
                    bool(manual_pay and manual_pay.get("status") == "completed"),
                    str(manual_pay.get("status") if manual_pay else "missing"),
                )
            else:
                expect("有收费项的缴费节点不能手动提交", blocked_submit, 422)

            order = await api(
                client,
                "POST",
                "/api/v1/student/payment/orders",
                token=student_token,
                json={"node_id": items["payment"]["node_id"]},
            )
            order_body = expect("创建缴费单", order, 200)
            record("订单待支付", order_body.get("status") == "pending", str(order_body.get("status")))

            paid = await api(
                client,
                "POST",
                f"/api/v1/student/payment/orders/{order_body['out_trade_no']}/mock-pay",
                token=student_token,
            )
            paid_body = expect("模拟支付", paid, 200)
            record("支付后订单已支付", paid_body.get("status") == "paid", str(paid_body.get("status")))

            flow_after_pay = await api(client, "GET", "/api/v1/student/flow", token=student_token)
            fap = expect("支付后读取流程", flow_after_pay, 200)
            pay_item = next(i for i in fap["items"] if i["code"] == "payment")
            record("缴费环节已完成", pay_item["status"] == "completed", pay_item["status"])

            # ---------- 11. 报到码与现场核验 ----------
            qr = await api(client, "GET", "/api/v1/student/checkin/qr", token=student_token)
            qr_body = expect("获取电子报到单", qr, 200)
            record("报到码 60 秒有效", qr_body.get("expires_in") == 60, str(qr_body.get("expires_in")))
            verify_node = next(
                (n for n in qr_body.get("nodes", []) if n.get("code") == "verify"), None
            )
            record("报到单包含现场核验环节", verify_node is not None)
            if verify_node is None:
                raise FlowError(f"报到单没有 verify 节点: {json.dumps(qr_body, ensure_ascii=False)[:1200]}")

            confirm = await api(
                client,
                "POST",
                "/api/v1/admin/checkin/confirm",
                token=school_token,
                school=school_id,
                json={
                    "student_id": student_id,
                    "node_id": verify_node["node_id"],
                    "method": "qr",
                    "token": qr_body["token"],
                },
            )
            confirm_body = expect("扫码核验", confirm, 200)
            record("核验后进度 100%", confirm_body.get("progress_percent") == 100, str(confirm_body.get("progress_percent")))
            record("核验后状态 checked_in", confirm_body.get("checkin_status") == "checked_in", str(confirm_body.get("checkin_status")))

            replay = await api(
                client,
                "POST",
                "/api/v1/admin/checkin/confirm",
                token=school_token,
                school=school_id,
                json={
                    "student_id": student_id,
                    "node_id": verify_node["node_id"],
                    "method": "qr",
                    "token": qr_body["token"],
                },
            )
            expect("同一报到码重放被拒绝", replay, 422)

            # ---------- 12. 最终数据核对 ----------
            final_flow = await api(client, "GET", "/api/v1/student/flow", token=student_token)
            final_body = expect("最终读取流程", final_flow, 200)
            record("最终完成度 100%", final_body.get("percent") == 100, str(final_body.get("percent")))
            statuses = {i["code"]: i["status"] for i in final_body["items"]}
            record(
                "必填环节全部完成/核验",
                all(statuses.get(c) in ("completed", "verified") for c in ("info", "material", "dorm", "payment", "verify")),
                json.dumps(statuses, ensure_ascii=False),
            )

            final_me = await api(client, "GET", "/api/v1/student/auth/me", token=student_token)
            final_me_body = expect("最终读取新生信息", final_me, 200)
            record("新生报到状态 checked_in", final_me_body.get("checkin_status") == "checked_in", str(final_me_body.get("checkin_status")))
            record("新生完成度 100", final_me_body.get("progress_percent") == 100, str(final_me_body.get("progress_percent")))

            students = await api(
                client,
                "GET",
                "/api/v1/admin/students",
                token=school_token,
                school=school_id,
                params={"q": STUDENT_NO},
            )
            stu_page = expect("管理端新生列表", students, 200)
            record("管理端可见该新生", stu_page.get("total") == 1, str(stu_page.get("total")))
            stu_row = stu_page["items"][0]
            record("管理端看到已报到", stu_row.get("checkin_status") == "checked_in", str(stu_row.get("checkin_status")))

            dashboard = await api(
                client, "GET", "/api/v1/admin/system/dashboard", token=school_token, school=school_id
            )
            dash_body = expect("管理端仪表盘", dashboard, 200)
            dash_checked = (dash_body.get("student") or {}).get("checked_in")
            record("仪表盘已报到 1 人", dash_checked == 1, str(dash_checked))

            stats = await api(
                client, "GET", "/api/v1/admin/schools/platform/stats", token=platform_token
            )
            stats_body = expect("平台总览", stats, 200)
            record(
                "平台统计包含学校",
                int(stats_body.get("school_count") or 0) >= 1,
                json.dumps(stats_body, ensure_ascii=False),
            )

            admin_denied = await api(client, "GET", "/api/v1/admin/auth/me", token=student_token)
            expect("学生令牌不能访问管理端", admin_denied, 401)

        ok = all(s["ok"] for s in STEPS)
        print("\n===== 结果 =====")
        print(f"步骤 {len(STEPS)}，通过 {sum(1 for s in STEPS if s['ok'])}，失败 {sum(1 for s in STEPS if not s['ok'])}")
        print(f"临时目录：{TMP}")
        out = TMP / "result.json"
        out.write_text(
            json.dumps(
                {
                    "ok": ok,
                    "school_code": SCHOOL_CODE,
                    "school_id": school_id if "school_id" in locals() else "",
                    "student_no": STUDENT_NO,
                    "steps": STEPS,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"结果文件：{out}")
        return 0 if ok else 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
