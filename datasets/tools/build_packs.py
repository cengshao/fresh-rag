"""生成 10 所学校的数据包骨架（datasets/schools/<code>/）。

说明：
- 学校名称、城市、类型、官网、院系专业方向来自公开信息，可信度标为 collected；
- 报到时间、宿舍楼名与房间结构、校内点位坐标、流程环节属于校内细节，
  公开渠道无法获取，统一按合理结构构造并标为 constructed / pending；
- 学生名单为演示数据（姓名、手机号、身份证均非真人），不参与任何真实业务。

用法：python datasets/tools/build_packs.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "schools"

# ---------------------------------------------------------------- 学校基础信息

SCHOOLS = [
    {
        "code": "QZTC", "name": "泉州师范学院", "short_name": "泉师",
        "city": "泉州", "province": "福建", "type": "师范",
        "website": "https://www.qztc.edu.cn", "theme": "#1E5EFF",
        "template": "comprehensive", "lng": 118.6180, "lat": 24.8730,
        "address": "福建省泉州市丰泽区东海大街 398 号",
        "departments": {
            "文学与传播学院": ["汉语言文学", "广播电视学"],
            "数学与计算机科学学院": ["数学与应用数学", "计算机科学与技术"],
            "外国语学院": ["英语", "商务英语"],
            "教育科学学院": ["小学教育", "学前教育"],
            "音乐与舞蹈学院": ["音乐学", "舞蹈学"],
            "美术与设计学院": ["美术学", "视觉传达设计"],
        },
        "extra_faqs": [
            ("师范生需要参加面试吗？", "部分师范专业入学后有面试或技能测试，具体安排由学院在报到后通知。", "教学", "师范,面试,技能测试"),
        ],
    },
    {
        "code": "UJS", "name": "江苏大学", "short_name": "江大",
        "city": "镇江", "province": "江苏", "type": "综合",
        "website": "https://www.ujs.edu.cn", "theme": "#0E8BFF",
        "template": "comprehensive", "lng": 119.5130, "lat": 32.2020,
        "address": "江苏省镇江市京口区学府路 301 号",
        "departments": {
            "机械工程学院": ["机械设计制造及其自动化", "机械电子工程"],
            "汽车与交通工程学院": ["车辆工程", "交通运输"],
            "能源与动力工程学院": ["能源与动力工程", "新能源科学与工程"],
            "电气信息工程学院": ["电气工程及其自动化", "自动化"],
            "医学院": ["临床医学", "医学检验技术"],
        },
        "extra_faqs": [],
    },
    {
        "code": "SDUT", "name": "山东理工大学", "short_name": "山理工",
        "city": "淄博", "province": "山东", "type": "理工",
        "website": "https://www.sdut.edu.cn", "theme": "#1E5EFF",
        "template": "comprehensive", "lng": 117.9950, "lat": 36.8080,
        "address": "山东省淄博市张店区新村西路 266 号",
        "departments": {
            "机械工程学院": ["机械设计制造及其自动化", "材料成型及控制工程"],
            "交通与车辆工程学院": ["车辆工程", "能源与动力工程"],
            "电气与电子工程学院": ["电气工程及其自动化", "电子信息工程"],
            "计算机科学与技术学院": ["计算机科学与技术", "软件工程"],
            "化学化工学院": ["化学工程与工艺", "应用化学"],
        },
        "extra_faqs": [],
    },
    {
        "code": "HEBUST", "name": "河北科技大学", "short_name": "河科大",
        "city": "石家庄", "province": "河北", "type": "理工",
        "website": "https://www.hebust.edu.cn", "theme": "#0E8BFF",
        "template": "comprehensive", "lng": 114.5200, "lat": 38.0100,
        "address": "河北省石家庄市裕华区裕翔街 26 号",
        "departments": {
            "机械工程学院": ["机械设计制造及其自动化", "过程装备与控制工程"],
            "材料科学与工程学院": ["材料成型及控制工程", "金属材料工程"],
            "电气工程学院": ["电气工程及其自动化", "自动化"],
            "信息科学与工程学院": ["计算机科学与技术", "通信工程"],
            "化学与制药工程学院": ["化学工程与工艺", "制药工程"],
        },
        "extra_faqs": [],
    },
    {
        "code": "HBUM", "name": "湖北医药学院", "short_name": "湖医药",
        "city": "十堰", "province": "湖北", "type": "医药",
        "website": "https://www.hbmu.edu.cn", "theme": "#00A88E",
        "template": "medical", "lng": 110.7900, "lat": 32.6300,
        "address": "湖北省十堰市茅箭区人民南路 30 号",
        "departments": {
            "临床医学院": ["临床医学", "麻醉学"],
            "护理学院": ["护理学", "助产学"],
            "药学院": ["药学", "临床药学"],
            "公共卫生与健康学院": ["预防医学", "健康服务与管理"],
        },
        "extra_faqs": [
            ("新生体检什么时候做？", "报到后一周内统一安排体检，需空腹，具体时间由辅导员在班级群通知。", "体检", "体检,空腹,时间"),
            ("白大衣什么时候发？", "军训期间统一发放，尺码在报到流程中登记。", "物资", "白大衣,服装,尺码"),
        ],
    },
    {
        "code": "GDUFE", "name": "广东财经大学", "short_name": "广财",
        "city": "广州", "province": "广东", "type": "财经",
        "website": "https://www.gdufe.edu.cn", "theme": "#1E5EFF",
        "template": "comprehensive", "lng": 113.3200, "lat": 23.0900,
        "address": "广东省广州市海珠区仑头路 21 号",
        "departments": {
            "经济学院": ["经济学", "数字经济"],
            "金融学院": ["金融学", "投资学"],
            "会计学院": ["会计学", "财务管理"],
            "工商管理学院": ["工商管理", "市场营销"],
            "法学院": ["法学", "社会工作"],
        },
        "extra_faqs": [],
    },
    {
        "code": "SCFAI", "name": "四川美术学院", "short_name": "川美",
        "city": "重庆", "province": "重庆", "type": "艺术",
        "website": "https://www.scfai.edu.cn", "theme": "#7C3AED",
        "template": "arts", "lng": 106.4700, "lat": 29.5600,
        "address": "重庆市沙坪坝区大学城北路 56 号",
        "departments": {
            "造型艺术学院": ["绘画", "雕塑"],
            "设计学院": ["视觉传达设计", "产品设计"],
            "建筑与环境艺术学院": ["环境设计", "建筑学"],
            "影视动画学院": ["动画", "影视摄影与制作"],
        },
        "extra_faqs": [
            ("乐器怎么搬运进校？", "大件乐器可凭录取通知书从北门专用通道进校，志愿者可协助搬运。", "交通", "乐器,搬运,北门"),
            ("作品集需要带原件吗？", "复试作品集需携带原件核验，建议同时准备电子版备份。", "材料", "作品集,原件,复试"),
        ],
    },
    {
        "code": "IMU", "name": "内蒙古大学", "short_name": "内大",
        "city": "呼和浩特", "province": "内蒙古", "type": "综合",
        "website": "https://www.imu.edu.cn", "theme": "#0E8BFF",
        "template": "comprehensive", "lng": 111.6900, "lat": 40.8100,
        "address": "内蒙古自治区呼和浩特市赛罕区大学西街 235 号",
        "departments": {
            "蒙古学学院": ["蒙古语言文学", "民族学"],
            "文学与新闻传播学院": ["汉语言文学", "新闻学"],
            "经济管理学院": ["经济学", "工商管理"],
            "计算机学院": ["计算机科学与技术", "软件工程"],
            "生命科学学院": ["生物科学", "生物技术"],
        },
        "extra_faqs": [
            ("民族语言授课专业怎么安排？", "蒙古语授课专业会在报到后统一说明授课安排与教材领取方式。", "教学", "蒙语,授课,教材"),
        ],
    },
    {
        "code": "USC", "name": "南华大学", "short_name": "南华",
        "city": "衡阳", "province": "湖南", "type": "综合",
        "website": "https://www.usc.edu.cn", "theme": "#1E5EFF",
        "template": "comprehensive", "lng": 112.5900, "lat": 26.8900,
        "address": "湖南省衡阳市蒸湘区常胜西路 28 号",
        "departments": {
            "机械工程学院": ["机械设计制造及其自动化", "智能制造工程"],
            "电气工程学院": ["电气工程及其自动化", "自动化"],
            "土木工程学院": ["土木工程", "建筑环境与能源应用工程"],
            "医学院": ["临床医学", "医学影像学"],
            "核科学技术学院": ["核工程与核技术", "辐射防护与核安全"],
        },
        "extra_faqs": [
            ("核类专业有特殊体检要求吗？", "核类相关专业按行业要求安排专项体检，具体项目由学院通知。", "体检", "核专业,体检,要求"),
        ],
    },
    {
        "code": "DALU", "name": "大理大学", "short_name": "理大",
        "city": "大理", "province": "云南", "type": "综合",
        "website": "https://www.dali.edu.cn", "theme": "#0E8BFF",
        "template": "comprehensive", "lng": 100.1700, "lat": 25.6900,
        "address": "云南省大理白族自治州大理市古城弘圣路 2 号",
        "departments": {
            "临床医学院": ["临床医学", "医学检验技术"],
            "药学院": ["药学", "中药学"],
            "工程学院": ["电气工程及其自动化", "计算机科学与技术"],
            "经济与管理学院": ["经济学", "旅游管理"],
            "文学院": ["汉语言文学", "汉语国际教育"],
        },
        "extra_faqs": [
            ("高原地区报到要注意什么？", "大理海拔约 2000 米，初到注意休息、多饮水，如有不适可到校医院就诊。", "生活", "高原,海拔,身体"),
        ],
    },
]

# ---------------------------------------------------------------- 通用数据

BASE_FAQS = [
    ("报到需要携带哪些材料？", "请携带录取通知书原件、身份证原件及复印件、一寸免冠照片若干，具体以学校通知为准。", "报到", "材料,证件,通知书", True),
    ("报到时间是什么时候？", "请以录取通知书与学校官网公布的报到时间为准，建议在报到日 8:00-18:00 到校，避开高峰。", "报到", "时间,日期,几点", True),
    ("宿舍可以提前入住吗？", "通常报到前一日开放入住，提前到校请先联系宿管值班室登记。", "宿舍", "宿舍,入住,提前", False),
    ("学费怎么缴纳？", "可通过学校财务平台在线缴纳，也可在报到现场缴费窗口办理。", "缴费", "学费,缴费,住宿费", True),
    ("家长车辆可以进校吗？", "报到日通常允许家长车辆进校，请按现场指引停放，具体以学校通知为准。", "交通", "车辆,停车,自驾", False),
    ("如何申请绿色通道？", "家庭经济困难新生可在报到现场「绿色通道」办理缓缴手续，也可在系统内提前提交申请。", "资助", "绿色通道,助学,贷款", False),
]

DORM_NAMES = ["1 号学生公寓", "2 号学生公寓", "3 号学生公寓", "4 号学生公寓", "研究生公寓"]
DORM_GENDERS = ["男", "女", "男", "女", "不限"]

FLOW_NODES = [
    {
        "code": "info", "name": "信息确认", "order_no": 1, "node_type": "form",
        "description": "核对姓名、身份证号、联系方式与紧急联系人", "icon": "user",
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
        "code": "material", "name": "材料上传", "order_no": 2, "node_type": "material",
        "description": "上传录取通知书、身份证正反面，等待辅导员审核",
        "icon": "camera", "estimated_minutes": 5,
        "need_verify": True, "verifier_role": "counselor",
        "required_materials": [
            {"key": "admission", "label": "录取通知书", "accept": "image", "max_count": 2, "required": True},
            {"key": "id_card", "label": "身份证正反面", "accept": "image", "max_count": 2, "required": True},
        ],
        "depends_on": ["info"],
    },
    {
        "code": "dorm", "name": "宿舍确认", "order_no": 3, "node_type": "form",
        "description": "选择宿舍床位或确认学校分配的床位", "icon": "home",
        "estimated_minutes": 5, "depends_on": ["material"],
    },
    {
        "code": "payment", "name": "费用缴纳", "order_no": 4, "node_type": "payment",
        "description": "缴纳学费与住宿费，已办理绿色通道的由学校审核后跳过",
        "icon": "wallet", "estimated_minutes": 5, "depends_on": ["dorm"],
    },
    {
        "code": "verify", "name": "现场核验", "order_no": 5, "node_type": "verify",
        "description": "到报到点出示报到码，工作人员核验身份并发放材料",
        "icon": "qr", "estimated_minutes": 6,
        "need_verify": True, "verifier_role": "counselor", "depends_on": ["payment"],
    },
    {
        "code": "finish", "name": "领取物资", "order_no": 6, "node_type": "offline",
        "description": "领取校园卡、军训服装与宿舍钥匙", "icon": "package",
        "estimated_minutes": 5, "need_verify": True, "verifier_role": "counselor",
        "depends_on": ["verify"],
    },
]

GUIDE_TEMPLATE = """# {name}新生报到指南（公开信息整理）

> 本文由学校公开信息整理，用于智能问答的知识来源，具体以学校当年正式通知为准。

## 报到时间与地点

{name}位于{city}，报到地点为{address}。报到时间请以录取通知书与学校官网公布为准，
建议在报到日 8:00 至 18:00 之间到校，避开上午高峰。

## 报到流程

1. 信息确认：核对姓名、身份证号、联系方式与紧急联系人。
2. 材料上传：录取通知书、身份证正反面照片，由辅导员在线审核。
3. 宿舍确认：可在系统内选择床位，也可到校后由宿管安排。
4. 费用缴纳：学费与住宿费支持线上缴纳；家庭经济困难学生可申请绿色通道。
5. 现场核验：到报到点出示电子报到单二维码，工作人员核验后发放材料。
6. 领取物资：校园卡、军训服装与宿舍钥匙。

## 需要携带的材料

- 录取通知书原件
- 身份证原件及复印件
- 一寸免冠照片若干
- 党团组织关系介绍信（按需）
- 户口迁移证（按需）

## 交通与接站

学校在主要车站设有迎新接站服务，具体时间与地点以学校公告为准。
自驾车辆请按现场指引停放，报到日通常允许家长车辆进校。

## 常见问题

- 宿舍可以提前入住吗？通常报到前一日开放，提前到校请联系宿管登记。
- 家长可以陪同吗？可以，宿舍区按规定时间开放。
- 忘记密码怎么办？初始密码为学号后 6 位加 Qm，首次登录需修改。

## 联系方式

迎新热线与各学院联系方式请以学校官网公布为准；也可在系统内向 AI 助手提问。
"""


def _meta(school: dict) -> dict:
    return {
        "name": school["name"],
        "code": school["code"],
        "short_name": school["short_name"],
        "city": school["city"],
        "province": school["province"],
        "school_type": school["type"],
        "website": school["website"],
        "address": school["address"],
        "intro": f"{school['name']}位于{school['province']}{school['city']}，是一所{school['type']}类普通高等学校。",
        "theme_color": school["theme"],
        "hotline": "",
        "report_start": "2026-09-05",
        "report_end": "2026-09-07",
        "template_key": school["template"],
        "campuses": [
            {
                "name": "主校区",
                "code": "MAIN",
                "address": school["address"],
                "longitude": school["lng"],
                "latitude": school["lat"],
                "zoom": 16,
            }
        ],
        "confidence": {
            "name": "collected",
            "website": "collected",
            "address": "collected",
            "departments": "collected",
            "report_start": "constructed",
            "report_end": "constructed",
            "campuses[0].longitude": "constructed",
            "campuses[0].latitude": "constructed",
            "dorms": "constructed",
            "flow": "constructed",
            "map": "constructed",
            "students": "constructed",
            "hotline": "pending",
        },
        "sources": {
            "official_site": school["website"],
            "note": "校名/地址/院系方向来自官网公开信息；报到时间、宿舍结构、点位坐标为示意值；学生为演示数据",
        },
    }


def _departments(school: dict) -> list[list[str]]:
    rows = [["department", "major", "level", "duration"]]
    for dept, majors in school["departments"].items():
        for major in majors:
            rows.append([dept, major, "本科", "4"])
    return rows


def _dorms(school: dict) -> list[list[str]]:
    rows = [["building", "code", "gender", "floors", "rooms_per_floor", "beds_per_room"]]
    for idx, (name, gender) in enumerate(zip(DORM_NAMES, DORM_GENDERS)):
        rows.append([f"{school['short_name']}{name}", f"D{idx + 1}", gender, "6", "6", "4"])
    return rows


def _map(school: dict) -> dict:
    lng, lat = school["lng"], school["lat"]
    abbr = school["short_name"]
    points = [
        {"name": f"{abbr}东门（迎新主入口）", "category": "gate", "longitude": round(lng + 0.0035, 6),
         "latitude": round(lat + 0.0010, 6), "address": "校园东侧", "description": "报到日车辆与新生主要入口",
         "open_time": "7:00-22:00", "is_key_point": True, "tags": ["入口", "接站"]},
        {"name": "新生报到大厅", "category": "service", "longitude": round(lng + 0.0018, 6),
         "latitude": round(lat + 0.0016, 6), "address": "学生活动中心一层",
         "description": "现场核验、材料补交、绿色通道集中办理", "open_time": "7:30-20:00",
         "is_key_point": True, "tags": ["报到", "核验", "绿色通道"]},
        {"name": f"{abbr}图书馆", "category": "study", "longitude": round(lng + 0.0006, 6),
         "latitude": round(lat + 0.0022, 6), "address": "校园中轴", "description": "报到期间不对外开放借阅",
         "open_time": "8:00-22:00", "is_key_point": False, "tags": ["学习"]},
        {"name": "第一学生食堂", "category": "canteen", "longitude": round(lng - 0.0008, 6),
         "latitude": round(lat + 0.0012, 6), "address": "生活区", "description": "报到日延长营业时间",
         "open_time": "6:30-21:00", "is_key_point": False, "tags": ["餐饮"]},
        {"name": "校医院", "category": "service", "longitude": round(lng - 0.0021, 6),
         "latitude": round(lat - 0.0006, 6), "address": "校园西北侧", "description": "体检与突发不适就诊",
         "open_time": "8:00-17:30", "is_key_point": False, "tags": ["医疗", "体检"]},
        {"name": f"{abbr}学生公寓区", "category": "dorm", "longitude": round(lng + 0.0009, 6),
         "latitude": round(lat - 0.0018, 6), "address": "生活区北侧", "description": "1-5 号学生公寓",
         "open_time": "全天", "is_key_point": True, "tags": ["宿舍", "入住"]},
    ]
    routes = [
        {"name": "东门 → 新生报到大厅", "route_type": "walk",
         "from_point": f"{abbr}东门（迎新主入口）", "to_point": "新生报到大厅",
         "waypoints": [], "description": "沿主路直行约 300 米，右手边学生活动中心",
         "steps": ["进东门后沿主路直行", "经过图书馆路口右转", "到达学生活动中心一层"], "is_recommended": True},
        {"name": "报到大厅 → 学生公寓区", "route_type": "walk",
         "from_point": "新生报到大厅", "to_point": f"{abbr}学生公寓区",
         "waypoints": [], "description": "沿生活区步道步行约 600 米",
         "steps": ["出活动中心左转", "沿生活区步道直行", "到公寓区门岗登记"], "is_recommended": True},
        {"name": "学生公寓区 → 第一学生食堂", "route_type": "walk",
         "from_point": f"{abbr}学生公寓区", "to_point": "第一学生食堂",
         "waypoints": [], "description": "穿过生活区广场即到",
         "steps": ["出公寓区向南", "穿过生活区广场", "食堂在右手边"], "is_recommended": False},
    ]
    return {"points": points, "routes": routes}


def _faqs(school: dict) -> list[list[str]]:
    rows = [["question", "answer", "category", "keywords", "is_hot"]]
    for item in [*BASE_FAQS, *school["extra_faqs"]]:
        q, a, cat, kw = item[0], item[1], item[2], item[3]
        hot = bool(item[4]) if len(item) > 4 else False
        rows.append([q, a, cat, kw, "1" if hot else "0"])
    return rows


def _students(school: dict) -> list[list[str]]:
    """演示新生：姓名/手机号均为构造值，不对应任何真实个人。"""
    surnames = ["陈", "林", "黄", "周", "吴", "郑"]
    given = ["知遥", "未晞", "书言", "以宁", "清和", "望舒"]
    depts = list(school["departments"].items())
    rows = [["student_no", "name", "gender", "department", "major", "class_name", "phone", "dorm_building"]]
    for idx in range(6):
        dept, majors = depts[idx % len(depts)]
        major = majors[0]
        no = f"2026{school['code'][:1]}{idx + 1:04d}"[:10]
        no = f"2026{idx + 1:02d}{school['code'][:1]}{idx + 1:03d}"
        rows.append([
            no, surnames[idx] + given[idx], "女" if idx % 2 else "男",
            dept, major, f"{major[:2]} 2601 班",
            f"1380000{idx + 1:04d}",
            f"{school['short_name']}{DORM_NAMES[idx % len(DORM_NAMES)]}",
        ])
    return rows


def _write_csv(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)


def build() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {"version": 1, "generated_by": "datasets/tools/build_packs.py", "schools": []}

    for school in SCHOOLS:
        folder = ROOT / school["code"].lower()
        folder.mkdir(parents=True, exist_ok=True)

        (folder / "meta.json").write_text(
            json.dumps(_meta(school), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _write_csv(folder / "departments.csv", _departments(school))
        _write_csv(folder / "dorms.csv", _dorms(school))
        (folder / "flow.json").write_text(
            json.dumps(
                {"name": f"{school['name']}新生报到流程", "code": "freshman-2026",
                 "version": 1, "description": "六环节标准流程，导入后可在管理端调整",
                 "nodes": FLOW_NODES},
                ensure_ascii=False, indent=2,
            ),
            encoding="utf-8",
        )
        (folder / "map.json").write_text(
            json.dumps(_map(school), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _write_csv(folder / "faqs.csv", _faqs(school))
        _write_csv(folder / "students.csv", _students(school))
        (folder / "guide.md").write_text(
            GUIDE_TEMPLATE.format(
                name=school["name"], city=school["city"], address=school["address"],
            ),
            encoding="utf-8",
        )

        manifest["schools"].append({
            "code": school["code"], "name": school["name"], "city": school["city"],
            "province": school["province"], "type": school["type"],
            "template": school["template"], "dir": school["code"].lower(),
        })
        print(f"已生成 {school['name']}（{school['code']}）")

    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"共 {len(SCHOOLS)} 所学校，清单：{ROOT / 'manifest.json'}")


if __name__ == "__main__":
    build()
