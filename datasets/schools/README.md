# 学校数据包规范

一个目录 = 一所学校。用 `python -m app.cli import-schools --dir datasets/schools` 批量导入。

## 目录结构

```
datasets/schools/
├── manifest.json           # 学校清单（代码/名称/城市/类型/模板），仅索引作用
└── <code>/                 # 目录名建议用学校代码小写
    ├── meta.json           # 必填：学校基础信息与校区
    ├── departments.csv     # 院系与专业
    ├── dorms.csv           # 宿舍楼与房间结构
    ├── flow.json           # 迎新流程（环节与依赖）
    ├── map.json            # 地图点位与推荐路线
    ├── faqs.csv            # 常见问题
    ├── students.csv        # 新生名单（演示数据）
    └── guide.md            # 报到指南，导入为知识库文档
```

除 `meta.json` 外均可缺省；缺省项在导入报告里记为 `skipped`，并在校验结果里给出 `pending` 提示。

## meta.json

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `name` | string | ✅ | 学校全称，≥2 字 |
| `code` | string | ✅ | 全局唯一，大写字母/数字/短横线，如 `QZTC` |
| `short_name` | string | | 简称，用于 H5 与地图点位命名 |
| `city` / `province` | string | | 城市与省份 |
| `school_type` | string | | 综合/理工/医药/师范/财经/艺术 |
| `website` | string | | 官网，用于追溯 |
| `address` | string | | 主校区地址 |
| `intro` | string | | 学校简介，H5 登录页展示 |
| `theme_color` | string | | H5 主题色，`#RRGGBB` |
| `hotline` | string | | 迎新热线 |
| `report_start` / `report_end` | date | | 报到窗口，`YYYY-MM-DD` |
| `template_key` | enum | | `comprehensive` / `medical` / `arts` |
| `campuses` | array | ✅ | 至少一个，第一项为主校区 |
| `confidence` | object | | 字段级可信度，见下 |
| `sources` | object | | 来源说明，便于复核 |

校区对象：`{name, code, address, longitude, latitude, zoom}`。

### confidence 约定

| 值 | 含义 | 处理方式 |
| --- | --- | --- |
| `collected` | 来自学校官网等公开信息 | 可直接使用，仍建议学校复核 |
| `constructed` | 按合理结构构造（如宿舍房间数、点位坐标） | 学校必须核对后修改 |
| `pending` | 缺失或待确认 | 导入报告的待办项，不编造 |

## departments.csv

```csv
department,major,level,duration
文学与传播学院,汉语言文学,本科,4
文学与传播学院,广播电视学,本科,4
```

院系名重复出现即自动归组；`major` 留空表示只建院系。

## dorms.csv

```csv
building,code,gender,floors,rooms_per_floor,beds_per_room
泉师1 号学生公寓,D1,男,6,6,4
```

房间号自动生成（楼层 + 两位序号），床位按 `beds_per_room` 生成。**房间结构为示意值**，导入后可在「宿舍床位」页调整。

## flow.json

```json
{
  "name": "泉州师范学院新生报到流程",
  "code": "freshman-2026",
  "version": 1,
  "nodes": [
    {"code": "info", "name": "信息确认", "order_no": 1, "node_type": "form", "depends_on": []}
  ]
}
```

节点字段与系统 `FlowNodeIn` 一致；`depends_on` 填前置环节的 `code`。导入后模板会自动发布并启用（同校区其余模板自动停用）。

## map.json

```json
{
  "points": [
    {"name": "东门", "category": "gate", "longitude": 118.62, "latitude": 24.87,
     "address": "校园东侧", "description": "迎新主入口", "open_time": "7:00-22:00",
     "is_key_point": true, "tags": ["入口"]}
  ],
  "routes": [
    {"name": "东门 → 报到大厅", "route_type": "walk",
     "from_point": "东门", "to_point": "报到大厅",
     "waypoints": [], "description": "步行约 300 米", "steps": ["直行"], "is_recommended": true}
  ]
}
```

`category` 可选：`gate` `service` `dorm` `canteen` `study` `sport` `parking` `other`。
路线距离/耗时/折线由系统按起终点与途经点自动估算，不需要手填。

## faqs.csv

```csv
question,answer,category,keywords,is_hot
报到需要携带哪些材料？,…,报到,"材料,证件",1
```

## students.csv

```csv
student_no,name,gender,department,major,class_name,phone,dorm_building
202601QTC001,陈知遥,男,文学与传播学院,汉语言文学,汉语 2601 班,13800000001,泉师1 号学生公寓
```

- 学号在**同一学校内**唯一；初始密码为学号后 6 位 + `Qm`
- `department` / `major` / `dorm_building` 必须与前面文件中的名称完全一致，否则会落成「未分配」
- 仓库内的名单均为**演示数据**，姓名与手机号为构造值，正式上线必须替换

## guide.md

报到指南正文，导入后会生成一条知识库文档（`status=pending`），需要执行 `python -m app.cli index all` 建立索引后 AI 才能检索到。

## 校验规则（导入前）

- 学校代码唯一、格式合法
- 校区与点位坐标在中国范围内（经度 73–136、纬度 3–54）
- 专业的院系必须在 `departments.csv` 中声明
- 流程依赖必须存在且无环
- 新生院系/专业/宿舍楼必须已在包内声明
- 包内学号不重复

`--dry-run` 只跑这些规则，不写库。
