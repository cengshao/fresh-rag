"""新建学校的初始化模板常量。

模板只生成「结构与示例」，不生成任何依赖真实坐标的地图点位——
无意义的假点位会误导管理员，点位必须由学校按实地取点录入。
"""

from __future__ import annotations

# 6 个标准报到环节（草稿态，管理员确认后发布）
NEW_SCHOOL_NODES: list[dict] = [
    {
        "code": "info",
        "name": "信息确认",
        "order_no": 1,
        "node_type": "form",
        "description": "核对姓名、身份证号、联系方式与紧急联系人",
        "icon": "user",
        "estimated_minutes": 3,
        "form_fields": [
            {"key": "name", "label": "姓名", "type": "text", "required": True},
            {"key": "phone", "label": "本人手机号", "type": "phone", "required": True},
            {"key": "emergency_contact", "label": "紧急联系人", "type": "text", "required": True},
            {"key": "emergency_phone", "label": "紧急联系人电话", "type": "phone", "required": True},
        ],
        "depends_on": [],
    },
    {
        "code": "material",
        "name": "材料上传",
        "order_no": 2,
        "node_type": "material",
        "description": "上传录取通知书、身份证正反面等材料，等待辅导员审核",
        "icon": "camera",
        "estimated_minutes": 5,
        "need_verify": True,
        "verifier_role": "counselor",
        "required_materials": [
            {"key": "admission", "label": "录取通知书", "accept": "image", "max_count": 2, "required": True},
            {"key": "id_card", "label": "身份证正反面", "accept": "image", "max_count": 2, "required": True},
        ],
        "depends_on": ["info"],
    },
    {
        "code": "dorm",
        "name": "宿舍确认",
        "order_no": 3,
        "node_type": "form",
        "description": "确认宿舍楼栋、房间号与床位，登记到校时间与随行人数",
        "icon": "home",
        "estimated_minutes": 2,
        "form_fields": [
            {"key": "room_no", "label": "房间号", "type": "text", "required": False},
            {"key": "arrival_time", "label": "预计到校时间", "type": "text", "required": False},
        ],
        "depends_on": ["info"],
    },
    {
        "code": "payment",
        "name": "费用缴纳",
        "order_no": 4,
        "node_type": "payment",
        "description": "登记学费、住宿费缴纳情况（支持线上通道对接）",
        "icon": "credit-card",
        "estimated_minutes": 5,
        "config": {"pay_channel": "offline"},
        "depends_on": ["dorm"],
    },
    {
        "code": "verify",
        "name": "现场核验",
        "order_no": 5,
        "node_type": "verify",
        "description": "携带录取通知书与身份证到报到点核验，领取校园卡",
        "icon": "shield",
        "estimated_minutes": 10,
        "need_verify": True,
        "verifier_role": "counselor",
        "depends_on": ["material", "payment"],
    },
    {
        "code": "finish",
        "name": "报到完成",
        "order_no": 6,
        "node_type": "notice",
        "description": "全部环节已完成，可前往宿舍入住",
        "icon": "check",
        "estimated_minutes": 1,
        "is_required": False,
        "depends_on": ["verify"],
    },
]

# 示例院系与专业（真实院系由管理员在「组织架构」维护）
NEW_SCHOOL_DEPARTMENTS: list[tuple[str, str, list[str]]] = [
    ("计算机学院", "CS", ["计算机科学与技术", "软件工程"]),
    ("经济管理学院", "EM", ["工商管理", "会计学"]),
    ("外国语学院", "FL", ["英语", "日语"]),
]

NEW_SCHOOL_FAQS: list[tuple[str, str, str, str, bool]] = [
    ("报到需要携带哪些材料？", "请携带录取通知书原件、身份证原件及复印件、一寸免冠照片若干，具体以学校通知为准。", "报到", "材料,证件,通知书", True),
    ("报到时间是什么时候？", "请以学校公布的报到时间为准，建议在报到日 8:00-18:00 到校，避开高峰。", "报到", "时间,日期,几点", True),
    ("宿舍可以提前入住吗？", "通常报到前一日开放入住，提前到校请先联系宿管值班室登记。", "宿舍", "宿舍,入住,提前", False),
    ("学费怎么缴纳？", "可通过学校财务平台在线缴纳，也可在报到现场缴费窗口办理。", "缴费", "学费,缴费,住宿费", True),
    ("家长车辆可以进校吗？", "报到日通常允许家长车辆进校，请按现场指引停放，具体以学校通知为准。", "交通", "车辆,停车,自驾", False),
    ("如何申请绿色通道？", "家庭经济困难新生可在报到现场「绿色通道」办理缓缴手续，需携带相关证明材料。", "资助", "绿色通道,助学,贷款", False),
]

# 知识库分类骨架（仅分类，不含文档）
KB_CATEGORIES: list[tuple[str, str]] = [
    ("general", "综合"),
    ("checkin", "报到流程"),
    ("dorm", "宿舍生活"),
    ("payment", "缴费与资助"),
    ("traffic", "交通出行"),
    ("study", "教学与选课"),
]
