---
name: 高校迎新系统（RAG）从零开发到上线
overview: 从零构建一个可上线的 RAG 高校迎新系统：Vue3 管理端可配置学校信息、迎新流程、校园地图与路线，FastAPI 后端提供 RBAC 权限、知识库 RAG 问答与业务接口，配套响应式 H5 学生端，并给出测试、部署、运维的完整落地步骤。
design:
  architecture:
    framework: vue
    component: tdesign
  styleKeywords:
    - 清爽专业
    - 校园蓝渐变
    - 卡片化配置
    - 轻玻璃拟态
    - 微动效
  fontSystem:
    fontFamily: PingFang-SC
    heading:
      size: 28px
      weight: 600
    subheading:
      size: 18px
      weight: 600
    body:
      size: 14px
      weight: 400
  colorSystem:
    primary:
      - "#1E5EFF"
      - "#0E8BFF"
      - "#00C2A8"
    background:
      - "#F5F7FB"
      - "#FFFFFF"
      - "#0F172A"
    text:
      - "#0F172A"
      - "#475569"
      - "#94A3B8"
      - "#FFFFFF"
    functional:
      - "#16A34A"
      - "#F59E0B"
      - "#EF4444"
      - "#1E5EFF"
todos:
  - id: scaffold
    content: 搭建后端分层骨架、Vue3 双前端工程与 Docker Compose 基础设施
    status: completed
  - id: db-auth
    content: 完成数据库模型与迁移，实现 JWT 认证、RBAC 权限与审计日志
    status: completed
    dependencies:
      - scaffold
  - id: school-config
    content: 实现学校信息配置后端接口与校区、院系、专业、宿舍、报到点、公告管理
    status: completed
    dependencies:
      - db-auth
  - id: flow-config
    content: 实现流程模板与节点编排接口，含依赖环检测与学生进度推进
    status: completed
    dependencies:
      - db-auth
  - id: map-config
    content: 实现地图点位与路线配置接口，接入高德 Key 与坐标校验
    status: completed
    dependencies:
      - db-auth
  - id: rag-pipeline
    content: 实现 RAG 全链路：解析切块、向量化、双路召回、重排、流式问答与引用
    status: completed
    dependencies:
      - db-auth
  - id: admin-ui
    content: 用 [skill:frontend-design] 完成管理端配置界面、流程编排与知识库问答测试台
    status: completed
    dependencies:
      - school-config
      - flow-config
      - map-config
      - rag-pipeline
  - id: h5
    content: 用 [skill:frontend-design] 实现 H5 报到进度、材料上传、地图导航与 AI 助手
    status: completed
    dependencies:
      - flow-config
      - map-config
      - rag-pipeline
  - id: test
    content: 补齐单元与接口测试、RAG 评测集，用 [skill:playwright-cli] 验证 6 条端到端主流程
    status: completed
    dependencies:
      - admin-ui
      - h5
  - id: deploy
    content: 配置 Nginx、HTTPS、备份脚本、监控告警、限流与健康检查并完成上线
    status: completed
    dependencies:
      - test
  - id: docs
    content: 输出需求、架构、数据库、RAG 评测、运维手册与上线验收清单
    status: completed
    dependencies:
      - deploy
---

## 产品概述

面向高校迎新季的一体化系统，由「管理配置端」与「新生 H5 端」组成。核心价值在于：学校无需改代码，即可在后台把本校的院系专业、报到点、迎新流程、校园地图与路线、知识库文档全部配置出来；新生在手机浏览器中按流程逐项完成报到，并随时向 AI 助手提问。

## 核心功能

### 管理端（桌面 Web）

- 学校基础信息配置：校名、Logo、简介、联系方式、校区（地址与地图中心点）、院系与专业、宿舍楼、报到点、通知公告、常见问题
- 迎新流程配置：新建流程模板与版本，编排环节（信息登记、材料上传、现场核验、缴费、领取物资等），设置环节顺序与前置依赖、所需材料、核验角色、关联报到点；支持启用/停用与版本切换
- 校园地图与路线配置：在高德地图上选点或拖拽标注建筑与报到点（分类、图标、开放时间、图文说明），绘制与维护推荐路线（起终点、途经点、步行/接驳车、耗时）
- 知识库与问答管理：上传 PDF/Word/Excel/网页，解析文档并自动切块建立索引，查看索引状态与失败原因；支持重建索引、启用/停用文档；提供问答测试台，查看召回片段并调整参数
- 新生与报到管理：批量导入新生名单、分配院系专业与宿舍、查看报到进度、审核材料、导出统计
- 权限与审计：管理员、院系管理员、辅导员分权；关键操作留痕

### 新生端（响应式 H5）

- 学号登录与首次改密
- 报到首页：倒计时、完成度、流程步骤条、待办提醒、公告
- 各环节办理：信息完善、材料拍照上传、查看核验结果与驳回原因
- 校园地图：查看报到点与推荐路线、一键唤起导航
- AI 智能问答：流式回答、引用来源、常见问题快捷提问、无答案时转人工入口
- 消息通知与个人中心

## 视觉与体验

管理端采用深色侧栏与浅色内容区的专业后台布局，配置项以卡片、分组标签页和抽屉表单承载，流程编排采用时间线与属性面板联动的可视化方式；H5 端以渐变欢迎卡加大圆角卡片呈现，步骤清晰、单手可操作。

## 一、技术栈

| 层次 | 选型 |
| --- | --- |
| 管理端前端 | Vue 3.4 + TypeScript + Vite 5 + TDesign Vue Next + Pinia + Vue Router + ECharts + 高德 JS API 2.0 |
| 学生端 H5 | Vue 3 + Vite 5 + TDesign Mobile Vue + postcss-px-to-viewport 适配 |
| 后端 | Python 3.11 + FastAPI + SQLAlchemy 2.0（async）+ asyncpg + Alembic + Pydantic v2 + structlog |
| 数据库 | PostgreSQL 16 + pgvector 0.7（业务数据与向量同库，减少一套中间件） |
| 缓存/队列 | Redis 7：缓存、限流、ARQ 异步任务队列 |
| RAG | 默认阿里 DashScope（text-embedding-v3 1024 维 + qwen-plus），抽象 Provider 支持 DeepSeek / 智谱切换；pypdf、python-docx、openpyxl、BeautifulSoup 解析；向量 + 全文双路召回 + RRF 融合 + bge-reranker 重排 |
| 部署 | Docker Compose + Nginx + Let's Encrypt，镜像 pgvector/pgvector:pg16 |


**关键决策说明**

- 前端拆为 `admin-web` 与 `h5-web` 两个应用：管理端依赖 ECharts、地图编辑器、桌面级组件库，H5 需严格控制包体积与触控交互，同仓分应用比单应用按路由分包更利于首屏性能与构建隔离，公共类型与请求层抽取为 `packages/shared`。
- 异步任务选 ARQ 而非 Celery：全链路 asyncio，无需额外 broker，运维面更小；文档解析与向量化属低频长任务，ARQ 足够。
- 流程编排不引入 BPMN 引擎：迎新流程是"线性步骤 + 前置依赖"的轻量 DAG，用节点表 + 依赖表 + 后端环检测即可，避免引擎复杂度与技术债。
- 向量与业务同库：单机部署下 pgvector 的 HNSW 索引可满足万级 chunk 检索；数据量增长后再评估独立向量库。

## 二、实现方案

### 架构设计

```mermaid
flowchart LR
  H5[H5 学生端] --> N[Nginx]
  AD[管理端] --> N
  N --> API[FastAPI]
  API --> PG[(PostgreSQL + pgvector)]
  API --> RD[(Redis)]
  API --> OSS[(对象存储/本地盘)]
  API --> WK[ARQ Worker]
  WK --> PG
  WK --> LLM[国内大模型 API]
  API --> LLM
  API --> AMAP[高德地图 API]
```

分层：`api`（路由与鉴权）→ `services`（业务编排）→ `models/schemas`（持久化与契约）→ `rag`（检索增强独立模块）→ `tasks`（异步任务）。RAG 模块只依赖 `LLMProvider` 协议，业务层不感知具体厂商。

### 数据模型（核心表）

- 组织与学校：`schools`、`campuses`（含地图 provider/key/中心点/缩放）、`departments`、`majors`、`dorm_buildings`、`checkin_points`
- 流程：`flow_templates`（含 version、status）、`flow_nodes`（code/order_no/type/required_materials/need_verify/verifier_role/point_id/config）、`flow_node_deps`
- 学生：`students`（身份证号 AES 加密、学号唯一）、`student_flow_progress`、`materials`（审核状态与驳回原因）
- 地图：`map_points`、`map_routes`（waypoints/polyline/distance/duration/type）
- 知识库：`kb_documents`（checksum、status、version、scope_org）、`kb_chunks`（content、embedding vector(1024)、tsvector、metadata）
- 问答：`chat_sessions`、`chat_messages`（citations、tokens、latency_ms、feedback）
- 系统：`users`、`roles`、`permissions`、`role_permissions`、`notices`、`faqs`、`system_configs`、`audit_logs`
- 索引：chunk 表建 HNSW（cosine）+ GIN（tsvector）；各业务表按 `campus_id`、`status`、`created_at` 建 B-tree。

### RAG 链路

上传 → 校验类型与大小 → 落盘（预签名直传或中转）→ ARQ 任务：解析（PDF 按页、Word 按标题层级、Excel 按行、网页正文提取）→ 清洗（去页眉页脚、空白归一）→ 结构化切块（500–800 token，overlap 80，保留标题路径与页码）→ 批量 Embedding → 写 chunk + tsvector → 状态回写。
查询：问题改写（多轮指代消解，可选）→ 向量 top30 + 全文 top30 → RRF 融合 → 重排 top8 → 阈值判断（低于阈值走兜底：展示相关 FAQ + 转人工）→ Prompt 严格约束"仅依据资料作答并给引用" → SSE 流式输出 → 落库引用与耗时。
增量策略：文档 checksum 不变则跳过；重建索引按文档粒度先删后插，事务内完成。

### 安全与合规

JWT（access 2h + refresh 7d，学生端 refresh 存 httpOnly Cookie）；密码 Argon2；身份证号加密存储、列表脱敏展示；上传白名单校验 + 大小限制 + 文件名重写；富文本 XSS 白名单过滤；CORS 白名单；接口限流（Redis 令牌桶，问答接口单独限额）；全量审计日志；个人信息采集页展示告知与同意。

### 性能要点

- 检索 P95 目标 < 1.5s，流式首字 < 2s；Embedding 批量 16 条/次调用
- HNSW 参数 m=16、ef_construction=64，查询 ef_search=40
- 高频 FAQ 与最近问答结果 Redis 缓存（TTL 10min，按问题归一化命中）
- 列表接口统一分页（默认 20，上限 100）；管理端图表按需聚合查询，禁止 N+1
- 前端路由懒加载、地图与 ECharts 按需引入、图片懒加载 + CDN

### 部署与运维

Docker Compose：`nginx`、`api`、`worker`、`postgres`、`redis`；Nginx 托管两个前端静态资源并反代 `/api`（SSE 需关闭缓冲、延长超时）；HTTPS 用证书自动续期；每日 `pg_dump` + 对象存储归档，每月恢复演练；`/healthz` + `/readyz`，结构化 JSON 日志按天轮转，异常接 Sentry 或 webhook 告警；密钥全部走环境变量/密钥管理，仓库仅保留 `.env.example`。上线前完成域名备案、等保测评材料准备。

## 三、目录结构

```
d:/桌面/高校迎新/
├── docker-compose.yml          # [NEW] nginx/api/worker/postgres/redis 编排，含健康检查与依赖顺序
├── .env.example                # [NEW] 全部环境变量样例（DB/Redis/JWT/LLM/OSS/高德 Key）
├── README.md                   # [NEW] 本地启动、构建、部署速查
├── docs/
│   ├── 01-需求与角色.md         # [NEW] 角色矩阵、用例、验收标准
│   ├── 02-架构与接口规范.md     # [NEW] 分层约定、RESTful 规范、错误码表
│   ├── 03-数据库设计.md         # [NEW] 表结构与索引说明
│   ├── 04-RAG方案与评测.md      # [NEW] 切块/检索/重排参数、评测集与指标
│   ├── 05-部署运维手册.md       # [NEW] 上线步骤、备份恢复、故障处理
│   └── 06-上线验收清单.md       # [NEW] 逐项勾选的功能/安全/性能验收
├── packages/shared/            # [NEW] 前后端共用 TS 类型、请求封装、常量
├── backend/
│   ├── pyproject.toml          # [NEW] 依赖与工具配置（ruff/mypy/pytest）
│   ├── Dockerfile              # [NEW] 多阶段构建，非 root 运行
│   ├── alembic/versions/       # [NEW] 迁移脚本，首版含全部表与 pgvector 扩展
│   ├── app/main.py             # [NEW] 应用装配、中间件、异常处理、路由注册、健康检查
│   ├── app/core/               # [NEW] config/security/deps/logging/exceptions/pagination/limiter
│   ├── app/db/                 # [NEW] async session、Base、初始化与种子数据
│   ├── app/models/             # [NEW] user/organization/school/flow/map/knowledge/student/notice/audit
│   ├── app/schemas/            # [NEW] 各模块请求响应模型与校验规则
│   ├── app/api/v1/admin/       # [NEW] school/flow/map/knowledge/student/notice 管理接口（写操作需权限）
│   ├── app/api/v1/student/     # [NEW] 报到进度/材料/地图/chat/公告
│   ├── app/services/           # [NEW] 业务编排：DAG 校验、流程推进、Excel 导入、审批流
│   ├── app/rag/provider.py     # [NEW] LLMProvider 协议与通义/DeepSeek/智谱实现、重试与超时
│   ├── app/rag/loader.py       # [NEW] 多格式解析与清洗
│   ├── app/rag/splitter.py     # [NEW] 结构化切块
│   ├── app/rag/indexer.py      # [NEW] Embedding 批量写入、增量与重建
│   ├── app/rag/retriever.py    # [NEW] 向量+全文双路召回、RRF 融合、权限过滤
│   ├── app/rag/reranker.py     # [NEW] 重排与阈值兜底
│   ├── app/rag/prompt.py       # [NEW] 系统提示词与上下文拼装、引用编号
│   ├── app/rag/evaluator.py    # [NEW] 评测集运行、Recall@K/MRR 报告
│   ├── app/tasks/              # [NEW] ARQ worker 配置与 ingest 任务
│   └── tests/                  # [NEW] 单元/接口/RAG 评测
├── admin-web/                  # [NEW] 管理端：登录、总览、学校配置、流程编排、地图标注、知识库、新生管理
├── h5-web/                     # [NEW] 学生端：登录、首页、流程办理、地图、AI 助手、我的
└── deploy/
    ├── nginx.conf              # [NEW] 静态托管、API 反代、SSE 配置、gzip、安全响应头
    ├── init.sql                # [NEW] 创建扩展与只读账号
    └── backup.sh               # [NEW] 每日备份脚本与保留策略
```

## 四、关键接口契约

```python
class LLMProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
    async def chat_stream(self, messages: list[dict], citations: list[dict]) -> AsyncIterator[str]: ...
    async def rerank(self, query: str, docs: list[str], top_n: int) -> list[tuple[int, float]]: ...

class FlowNodeConfig(BaseModel):
    code: str
    name: str
    order_no: int
    node_type: Literal["form", "material", "verify", "payment", "offline"]
    required_materials: list[str] = []
    need_verify: bool = False
    verifier_role: str | None = None
    checkin_point_id: UUID | None = None
    depends_on: list[str] = []
```

后端保存流程模板时统一校验：依赖节点必须存在、不得自依赖、全图无环（拓扑排序），失败返回 422 与具体节点定位信息。

## 设计风格

清爽专业的校园科技感：以校园蓝为主色，青绿为强调色，浅灰蓝背景衬托纯白卡片，配合极轻的玻璃拟态与柔和投影；交互强调即时反馈与顺滑过渡，避免拥挤表格堆砌。

## 管理端

深色侧边导航（图标加文字，可折叠）加浅色内容区，顶部为面包屑与校区切换器。配置类页面统一「左侧分组导航 + 中部表单或表格 + 右侧抽屉编辑」三段式，保存后行内高亮提示。流程编排页左侧为模板版本列表，中部为可拖拽节点时间线并以连线表达依赖，右侧为节点属性面板，节点状态用颜色区分。地图标注页全屏地图加左侧点位列表悬浮卡，顶部工具栏切换「点位/路线/底图」，点击地图弹出新增点位气泡，路线以蓝色渐变折线加途经点圆点呈现。

## H5 学生端

顶部渐变欢迎卡展示校名、姓名、报到倒计时与完成度环形进度，下滑为步骤条卡片（已完成打勾、当前高亮、未开始置灰）、四宫格快捷入口（地图导航、材料上传、AI 助手、通知）、公告跑马灯。AI 助手页为对话气泡流，回答下方附引用来源卡片（文档名加片段摘要，可展开），底部常用问题 chips 与输入框，支持停止生成与点赞点踩。全局底部 Tab 栏四项，圆角安全区适配。

## 交互与响应式

管理端适配 1280px 以上桌面，侧栏在 1024px 折叠为图标；H5 以 375px 为基准，使用 vw 适配，点击目标不小于 44px，卡片按压有轻微缩放与涟漪反馈。加载态统一骨架屏，空态提供引导操作按钮，错误提示使用行内提示而非弹窗。

## Agent Extensions

### Skill

- **frontend-design**
- Purpose: 生成管理端与 H5 端符合上述视觉规范的高完成度界面代码，避免通用后台模板观感
- Expected outcome: 管理端深色侧栏布局、流程编排时间线、地图标注页与 H5 首页、AI 助手页具备统一设计语言与动效
- **playwright-cli**
- Purpose: 对登录、学校配置保存、流程编排、文档上传建索引、学生报到推进、AI 问答流式输出等关键链路做端到端验证
- Expected outcome: 产出可复跑的 E2E 用例与截图证据，确认 6 条主流程全部通过