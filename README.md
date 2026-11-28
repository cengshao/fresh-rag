# 高校迎新多校平台（Fresh RAG）

**一套系统托管多所学校**：平台超管建校并分配管理员，每所学校独立配置校情、迎新流程、校园地图与知识库，数据完全隔离；新生在 H5 先选学校再登录，按步骤办完报到并随时向 AI 助手提问。

- 管理端：`admin-web`（Vue 3 + Vite + TypeScript + Tailwind CSS）
- 学生端 H5：`h5-web`（Vue 3 + Vite + TypeScript + Tailwind CSS，移动优先）
- 后端：`backend`（Python 3.11+ / FastAPI / SQLAlchemy 2.0 async / PostgreSQL + pgvector）

## 上线前必读

生产数据库必须先执行 `python -m app.cli db-upgrade`（已有库加 `--stamp-existing`），
应用默认 `SCHEMA_MODE=validate`，不会在启动时隐式建表。安全项见
[`docs/30-安全加固清单.md`](docs/30-安全加固清单.md)。

敏感材料（录取通知书、身份证照片）**不再通过 `/uploads` 公开访问**，一律走
`/api/v1/files/material/{id}?token=...` 鉴权网关。部署时请确认：

1. Nginx 中 `/uploads/` 已改为 `return 404`（见 `deploy/nginx.conf`）；
2. 首次上线执行 `./deploy/preflight.sh` 自检；
3. 新生首次登录会被强制改密，改密后旧令牌立即失效。

未实现能力（在线缴费、短信/微信推送）与已实现边界（单机部署、令牌存储、RAG 指标口径）
统一记录在 [`docs/46-已知限制与未实现能力.md`](docs/46-已知限制与未实现能力.md)，
验收与答辩前请先读这份，避免把「未接线」当成 bug。

## 核心能力

| 模块 | 能力 |
| --- | --- |
| 多校租户 | 平台超管建校（模板初始化 / 克隆已有学校 / 空白）、启用停用归档、分配管理员、跨校汇总；`school_id` 全链路隔离，越权统一 404 |
| 学校信息 | 校名、校徽、简介、报到时间窗、迎新热线、主题色；多校区管理 |
| 组织架构 | 院系、专业、宿舍楼、报到点，支持层级挂载与排序 |
| 迎新流程 | 流程模板版本化管理、节点编排（表单/材料/核验/缴费/线下/提示）、前置依赖 DAG、环检测、发布与启用 |
| 校园地图 | 支持手绘平面图作底图（两点定标配准，点位与建筑严格对齐）或高德地图标注、推荐路线与距离/耗时估算 |
| 知识库 | 上传 PDF/Word/Excel/Markdown/HTML，自动解析切块、向量化、双路召回、重排、带引用流式问答；后台维护的 FAQ 自动重建进索引（`POST /admin/knowledge/faq-sync` 或 `python -m app.cli faq-index`） |
| 新生管理 | Excel 批量导入、报到进度、材料审核、环节核验、导出统计 |
| 现场效率 | 电子报到单（60 秒动态二维码）、扫码/输码核销、环节预约叫号、现场大屏 |
| 宿舍床位 | 楼栋-房间-床位三级、学生自助选床（15 分钟锁）、管理员批量分配与释放 |
| 办理增强 | 绿色通道等通用申请单审批、行程接站登记与名单导出、军训服装尺码统计 |
| 消息触达 | 站内消息中心（全校/院系/个人三级受众）、未读红点、一键催办 |
| 数据报表 | 院系完成率、环节漏斗、未报到预警名单、CSV 口径导出 |
| AI 办事 | 回答附带可点击动作（查地图/传材料/选宿舍/开报到码）、未命中问题一键转 FAQ |
| 平台运营 | 三套建校模板（综合/医药/艺术）、学校数据包 zip 导入（校验/导入/自动建首任管理员）、学校用量统计、配置导出导入、平台公告下发 |
| 权限与审计 | JWT + RBAC 四类角色、敏感字段 AES-GCM 加密、全量写操作审计、院系数据范围收口 |

## 目录结构

```
.
├── admin-web/            管理端前端
├── h5-web/               学生端 H5
├── backend/              FastAPI 后端
│   ├── app/
│   │   ├── api/v1/       路由（public / admin / student）
│   │   ├── core/         配置、安全、依赖、日志、异常、限流
│   │   ├── db/           会话、基类、初始化与演示数据
│   │   ├── models/       ORM 模型
│   │   ├── rag/          解析、切块、索引、检索、重排、Prompt、评测
│   │   ├── schemas/      Pydantic 契约
│   │   ├── services/     业务编排（认证、流程、导入、问答、审计）
│   │   └── cli.py        运维命令
│   ├── alembic/          数据库迁移
│   └── tests/            单元 / 接口 / 评测集
├── deploy/               Nginx、证书、备份与巡检脚本
├── docs/                 需求、架构、数据库、RAG、运维、验收文档
└── docker-compose.yml    生产编排（nginx/api/worker/postgres/redis/certbot）
```

## 本地快速启动（零中间件）

开发环境默认使用 **SQLite + 进程内向量检索**，无需安装 PostgreSQL、Redis 或 Docker。

```bash
# 1) 后端
cd backend
python -m venv .venv
# Windows: .\.venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

首次启动会自动建表，并只写入**基线数据**（权限、角色、平台超管），不会自动创建任何学校。

需要演示数据时手动执行：

```bash
python -m app.cli seed-demo     # 创建「启明大学」演示校（5 个院系、7 个流程节点、12 个地图点位、3 份知识文档、6 名新生）
```

清空重建（会删除全部业务数据）：

```bash
python -m app.cli init-db --reset
```

```bash
# 2) 管理端（另开终端）
cd admin-web
npm install
npm run dev          # http://localhost:5173

# 3) 学生端 H5（另开终端）
cd h5-web
npm install
npm run dev          # http://localhost:5174/m/
```

### 演示账号

| 角色 | 账号 | 密码 | 能做什么 |
| --- | --- | --- | --- |
| 平台超管 | `admin` | `Admin@12345` | 建校、启停学校、数据包导入、跨校总览 |
| 学校管理员 | `qztc_admin` | `Qztc@12345` | 泉州师范学院的全部配置与新生管理（首次登录需改密） |
| 新生（已激活示例） | `2026110001` | `MockPass2026` | 福建理工大学，可直接登录 |
| 新生（待激活） | 见 `datasets/schools/<code>/students.csv` | — | 7 校各 100 名，需先在 H5 激活 |

> **强制激活由环境变量控制**：生产模板 `.env.prod.example` 已设为
> `STUDENT_REQUIRE_ACTIVATION=true`，所有学生必须先在 H5 登录页点「用学号激活账号」，
> 用「学号 + 姓名 + 身份证后 6 位」认领名单账号并自设密码，之后才能登录。
> 初始密码「学号后 6 位 + `Qm`」只在导入时生成，不能绕过激活。
> 本地演示若临时关闭该开关，请勿把关闭状态带到生产。
> 名单与身份证见 `datasets/schools/<code>/students.csv`，规则详见 [`docs/22-新生账号激活.md`](docs/22-新生账号激活.md)。
>
> 当前库内 7 所启用学校（泉州师范学院、福建理工、福建农林、福州大学、华侨、集美、厦门），
> 另有归档状态的评测语料库（`EVAL`，用于 RAG 评测，勿删）。

### 接入真实大模型

```bash
cd backend
cp ../.env.example .env
# 编辑 .env：
#   LLM_PROVIDER=dashscope
#   LLM_API_KEY=sk-xxxx
#   EMBEDDING_MODEL=text-embedding-v3
```

支持 `dashscope`（通义）、`deepseek`、`zhipu`、`openai` 四家 OpenAI 兼容接口。
`LLM_PROVIDER=mock` 时使用特征哈希向量 + 抽取式回答，**无密钥也能跑通完整 RAG 链路**（仅用于演示与测试，回答质量弱于真实模型）。

> **DeepSeek 没有 embedding 接口**：对话可用 DeepSeek，向量需另配 `EMBEDDING_PROVIDER=dashscope` + `EMBEDDING_API_KEY`，
> 否则会自动降级为哈希向量（日志会打印 `回退特征哈希向量`）。
>
> **通义 embedding 单批上限 10 条**：需同时设置 `EMBED_BATCH_SIZE=10`（默认 16 会返回 400 并降级）。
> 切换 embedding 模型后必须 `python -m app.cli index all` 重建索引，并重新校准 `RAG_ABSTAIN_COVERAGE`。

切换模型后需重建索引：管理端「知识库 → 重建索引」，或执行 `python -m app.cli index all`。

### 配置高德地图

两种方式，任选其一：

1. 管理端「校园地图 → 地图 Key」填写 JS API Key 与安全密钥；
2. `.env` 中设置 `AMAP_JS_KEY`、`AMAP_SECURITY_CODE`。

未配置时，系统使用等比投影示意图（仍可录入点位与路线），H5 端「导航」按钮会直接唤起高德 App / 网页导航。

### 维护校园地图（非技术操作）

换底图、两点校准、拖动点位、配路线与回退都在管理端「校园地图」完成，不需要改代码。
逐步操作与常见问题见 [`docs/25-校园地图维护说明.md`](docs/25-校园地图维护说明.md)；
学校管理员的整体上手流程、导入/权限/回收站见 [`docs/26-学校管理员上手指南.md`](docs/26-学校管理员上手指南.md)，
可用性测试任务卡见 [`docs/27-可用性测试脚本与任务卡.md`](docs/27-可用性测试脚本与任务卡.md)。
错误码、可观测性与安全清单见 [`docs/28-错误码字典.md`](docs/28-错误码字典.md)、
[`docs/29-可观测性与告警.md`](docs/29-可观测性与告警.md)、
[`docs/30-安全加固清单.md`](docs/30-安全加固清单.md)；
上线演练、压测与 CSP/Cookie 见 [`docs/31-上线演练与回滚手册.md`](docs/31-上线演练与回滚手册.md)、
[`docs/32-压测与容量基线.md`](docs/32-压测与容量基线.md)、
[`docs/33-CSP与Cookie上线手册.md`](docs/33-CSP与Cookie上线手册.md)。

## 毕设实验（可复现）

```bash
cd backend

# 1) 构建评测语料库（10 所学校的报到指南汇总到 EVAL 校，约 80 切片）
python scripts/build_eval_corpus.py

# 2) 四组消融 + 阈值敏感性，结果落 results/
python -m app.cli experiment ablation --dataset tests/rag_eval_v2.jsonl \
  --out ../results/ablation-table.md

# 3) 越权矩阵（33 组合，跨校一律 404）
python -m app.cli experiment matrix

# 4) 并发一致性（抢床 1/19、同 jti 仅落 1 条）
python -m app.cli experiment concurrency

# 5) 压测（需先关闭限流：.env 里 RATE_LIMIT_ENABLED=false，测完改回）
python scripts/loadtest.py --endpoint /api/v1/public/schools --total 400 --concurrency 50

# 6) 可用性量表
python scripts/usability.py --sheet usability.csv
python scripts/usability.py --score usability.csv
```

实验结论、局限与答辩讲稿见 `docs/09`–`docs/12`。

> 本地 `.env` 已接入通义 `text-embedding-v3`；`LLM_PROVIDER=mock` 或无密钥时仍会回退
> 特征哈希向量。切换 embedding 后需 `python -m app.cli index all` 重建索引并重跑全部实验。

## 测试与评测

```bash
cd backend
pytest -q                                   # 全量用例（隔离、令牌、核销、床位、报表、拒答、迁移、文件路径、账号激活、预约时区）
python -m app.cli evaluate --dataset tests/rag_eval_v2.jsonl   # RAG 评测（60 条五层样本）
python scripts/smoke_tenant.py              # 多租户端到端冒烟（需服务已启动）
python scripts/e2e_materials.py             # 材料上传→审核链路

# 模拟学生：先生成数据包，再导入并启用流程（7 校各 100 人）
python ../datasets/tools/generate_mock_students.py
python scripts/seed_mock_students.py
```

当前基线（`tests/rag_eval_v2.jsonl` 60 条，两次口径不同，不要混用）：

| 条件 | Recall@K | MRR | 关键词 | 拒答 | 引用 | 平均检索 |
| --- | --- | --- | --- | --- | --- | --- |
| 本地 `.env` 实测（通义 `text-embedding-v3`，2026-11-06 复测） | 100% | 0.975 | 100% | 92.31% | 100% | 1.3–2.1 s（含 embedding 往返） |
| `LLM_PROVIDER=mock`（哈希向量，历史基线） | 76.67% | 0.756 | 100% | 92.31% | 76.67% | 14 ms |

> 上表第一行原先记的是 78.33% / 0.764，那是更早版本的代码，之后切块与重排改过多轮但
> 基线没同步，属于过期数字。2026-11-06 复测为 100% / 0.975，`LLM_PROVIDER=mock`
> 一行是哈希向量下的历史基线，未重测，不要与第一行混用。
>
> 换 embedding 模型、改切块参数或换语料后必须重跑并重新校准 `RAG_ABSTAIN_COVERAGE`；
> 两套数字不能直接与别人的系统比较，只能用于本项目的版本间回归。
>
> **评测集规模限制**：`rag_eval_v2.jsonl` 对应的评测校只有 80 个 chunk，小于关键词召回
> 候选池的截断阈值（原 300），所以「先截断后排序」这类规模性问题在这个集合上是零差异。
> 该类修复由 `tests/test_retriever_keyword_order.py` 用 351 条构造数据覆盖，不能指望
> 端到端评测给出信号。

> 拒答由 `app/rag/answerability.py` 在检索后判定，不再靠调阈值硬凑；
> 接入真实 embedding 后需重跑评测并重新校准 `RAG_ABSTAIN_COVERAGE`。

### 质量门禁（提交前自检）

```bash
# Windows
powershell -ExecutionPolicy Bypass -File scripts/quality.ps1

# macOS / Linux / CI
bash scripts/quality.sh
```

依次执行 ruff、mypy（核心模块）、pytest + 覆盖率（门槛 75%，当前 78.57%）、
`db-check`，以及两个前端应用的 `typecheck / lint / vitest`。
CI 配置见 `.github/workflows/quality.yml`，不依赖 PostgreSQL / Redis / 模型 Key。
细则见 [`docs/21-质量门禁与测试指南.md`](docs/21-质量门禁与测试指南.md)，
全栈审查见 [`docs/23-代码审查与流程测试报告.md`](docs/23-代码审查与流程测试报告.md)，
全流程验证（210 个 API + 35 条浏览器用例）见
[`docs/24-全流程测试报告.md`](docs/24-全流程测试报告.md)。

### 浏览器全流程（Playwright）

使用系统安装的 Edge（`channel: 'msedge'`），不依赖 Chromium 下载；
Playwright 会自动启动后端（8000）、管理端（5173）与学生端（5174）。

```bash
cp backend/data/fresh_rag.db backend/data/review-e2e.db
cd backend && python scripts/prepare_ui_fixtures.py
cd ../admin-web && npm run test:e2e
```

测试会逐页走查管理端 19 页与 H5 15 页，并覆盖首次改密、账号激活、
现场核销、AI 问答等写流程；截图与 HTML 报告写入 `results/e2e-20261026/`。

## 批量接入真实学校

10 所学校的配置骨架已放在 `datasets/schools/`（含院系专业、宿舍床位、流程、地图点位、FAQ、报到指南与演示新生）：

```bash
cd backend
python -m app.cli import-schools --dir ../datasets/schools --dry-run   # 只校验
python -m app.cli import-schools --dir ../datasets/schools --report ../import-report.csv
python -m app.cli index all                                            # 建知识库索引
```

命令幂等，可重复执行；只补缺失段。数据包规范见 [`docs/07-学校数据包规范.md`](docs/07-学校数据包规范.md)，
命令与排错见 [`docs/08-批量导入手册.md`](docs/08-批量导入手册.md)。

> 包内新生为**演示数据**（姓名/手机号/身份证均为构造值）；报到日期、宿舍结构、点位坐标为示意值，
> 上线前必须由学校替换。

## 多校使用流程

```
平台超管 admin 登录
  → 平台总览 / 学校管理 → 新建学校（模板 / 克隆 / 空白 + 首任管理员）
  → 顶部学校切换器切到该校，或该校管理员自行登录
  → 校内配置学校信息、组织架构、迎新流程、地图路线、知识库
  → 导入新生名单 → H5 选校登录走通报到
```

**隔离规则**：管理端租户接口由 `X-School-Id` 指定学校（平台超管必填、学校管理员强制本校）；
跨校访问一律返回 404，学校停用后本校账号无法登录、超管只能只读查看。

## 生产部署

### 方式一：云服务器一键部署（推荐新机器）

没有域名、只想先把系统跑起来验收：

```bash
# 1) 探测环境（只读，不改系统）
curl -fsSL https://gitee.com/zzzz44444/fresh-rag/raw/main/deploy/probe-server.sh | bash

# 2) 一键部署（装 Docker、生成密钥、建库、构建、导入 10 校、建索引、自检）
curl -fsSL https://gitee.com/zzzz44444/fresh-rag/raw/main/deploy/bootstrap-server.sh \
  -o /tmp/bootstrap.sh && sudo bash /tmp/bootstrap.sh --llm-key 'sk-你的Key'
```

部署完成后访问 `http://公网IP:8080/`（管理端）与 `/m/`（学生端）。
备案完成后执行 `DOMAIN=... EMAIL=... sudo bash deploy/enable-https.sh` 切到 443。

完整说明：[`docs/17-阿里云部署手册.md`](docs/17-阿里云部署手册.md)。

### 方式二：手工部署（已有域名与证书）

```bash
cp .env.prod.example .env      # 填写数据库密码、SECRET_KEY、模型 Key
docker compose build
docker compose up -d postgres redis api worker
docker compose run --rm api python -m app.cli init-db

# 申请证书（首次）
DOMAIN=fresh.example.edu.cn EMAIL=admin@example.edu.cn ./deploy/init-letsencrypt.sh
docker compose up -d web
```

上线前请完成：域名备案、`SECRET_KEY` 与 `FIELD_ENCRYPT_KEY` 替换、关闭 `DOCS_ENABLED`、配置 `ALERT_WEBHOOK`、挂载 `backup.sh` 与 `healthcheck.sh` 定时任务。

详细步骤见 [`docs/05-部署运维手册.md`](docs/05-部署运维手册.md)，逐项核对见 [`docs/06-上线验收清单.md`](docs/06-上线验收清单.md)。

## 关键设计取舍

- **学校为唯一租户根，`school_id` 显式冗余**：不靠 `campus → school` 推导，避免每条查询都要 JOIN、漏一处就串校；`campus_id` 视为不可信入参，必须过 `require_campus()` 校验。
- **子表不冗余 `school_id`**：专业、流程节点、进度、材料通过父级归属校验隔离；唯一例外是 `kb_chunks`（向量检索要能在 SQL 层先按学校过滤再排序）。
- **前端拆两个应用**：管理端要地图编辑器与桌面级表格，H5 需严格控制首屏体积与触控体验，同仓分应用优于单应用按路由分包。
- **向量与业务同库**：单机部署下 pgvector HNSW 足以支撑万级切片；本地无 PostgreSQL 时自动退化为进程内 numpy 检索，保证开发零依赖。
- **不引入 BPMN 引擎**：迎新流程本质是「线性步骤 + 前置依赖」，用节点表 + 依赖表 + 拓扑排序校验即可，避免引擎带来的复杂度与技术债。
- **文档索引用进程内后台任务 + 兜底 worker**：上传即触发索引；`app.worker` 周期性重试 pending/failed 文档，进程重启也不会丢任务，比引入独立队列组件更轻。
- **管理端未使用组件库**：按设计规范自建 Tailwind 组件（表格、抽屉、表单、地图画布），换取一致的视觉语言与更小的产物体积。
