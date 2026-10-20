# 高校迎新智能服务系统（Fresh RAG）

面向高校迎新季的一体化系统：**管理员在后台把学校信息、报到流程、校园地图与知识库全部配置出来，新生在手机浏览器里按步骤办完报到，并随时向 AI 助手提问。**

- 管理端：`admin-web`（Vue 3 + Vite + TypeScript + Tailwind CSS）
- 学生端 H5：`h5-web`（Vue 3 + Vite + TypeScript + Tailwind CSS，移动优先）
- 后端：`backend`（Python 3.11+ / FastAPI / SQLAlchemy 2.0 async / PostgreSQL + pgvector）

## 核心能力

| 模块 | 能力 |
| --- | --- |
| 学校信息 | 校名、校徽、简介、报到时间窗、迎新热线、主题色；多校区管理 |
| 组织架构 | 院系、专业、宿舍楼、报到点，支持层级挂载与排序 |
| 迎新流程 | 流程模板版本化管理、节点编排（表单/材料/核验/缴费/线下/提示）、前置依赖 DAG、环检测、发布与启用 |
| 校园地图 | 高德地图标注点位与分类、绘制推荐路线、按点位自动估算距离/耗时/折线；无 Key 时使用等比示意图 |
| 知识库 | 上传 PDF/Word/Excel/Markdown/HTML，自动解析切块、向量化、双路召回、重排、带引用流式问答 |
| 新生管理 | Excel 批量导入、报到进度、材料审核、环节核验、导出统计 |
| 权限与审计 | JWT + RBAC 四类角色、敏感字段 AES-GCM 加密、全量写操作审计 |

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

首次启动会自动建表并写入「启明大学」演示数据（含 5 个院系、7 个流程节点、12 个地图点位、3 份知识文档、6 名新生）。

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

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 超级管理员 | `admin` | `Admin@12345` |
| 辅导员 | `counselor01` | `Counselor@123` |
| 新生（林知遥） | `2026010101` | `010101Qm` |

> 新生初始密码规则：学号后 6 位 + `Qm`。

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

切换模型后需重建索引：管理端「知识库 → 重建索引」，或执行 `python -m app.cli index all`。

### 配置高德地图

两种方式，任选其一：

1. 管理端「校园地图 → 地图 Key」填写 JS API Key 与安全密钥；
2. `.env` 中设置 `AMAP_JS_KEY`、`AMAP_SECURITY_CODE`。

未配置时，系统使用等比投影示意图（仍可录入点位与路线），H5 端「导航」按钮会直接唤起高德 App / 网页导航。

## 测试与评测

```bash
cd backend
pytest -q                                   # 42 个单元与接口测试
python -m app.cli evaluate --dataset tests/rag_eval.jsonl   # RAG 评测
python scripts/smoke_test.py                # 端到端冒烟（不启动服务）
```

当前基线（mock provider，10 条评测样本）：

```
Recall@K      : 100.00%
MRR           : 0.850
关键词命中率  : 100.00%
平均检索耗时  : 6 ms
```

## 生产部署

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

- **前端拆两个应用**：管理端要地图编辑器与桌面级表格，H5 需严格控制首屏体积与触控体验，同仓分应用优于单应用按路由分包。
- **向量与业务同库**：单机部署下 pgvector HNSW 足以支撑万级切片；本地无 PostgreSQL 时自动退化为进程内 numpy 检索，保证开发零依赖。
- **不引入 BPMN 引擎**：迎新流程本质是「线性步骤 + 前置依赖」，用节点表 + 依赖表 + 拓扑排序校验即可，避免引擎带来的复杂度与技术债。
- **文档索引用进程内后台任务 + 兜底 worker**：上传即触发索引；`app.worker` 周期性重试 pending/failed 文档，进程重启也不会丢任务，比引入独立队列组件更轻。
- **管理端未使用组件库**：按设计规范自建 Tailwind 组件（表格、抽屉、表单、地图画布），换取一致的视觉语言与更小的产物体积。
