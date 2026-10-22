---
name: H5 改造：美团式服务聚合首页 + AI 搜索式聊天页
overview: 把学生端从「欢迎卡 + 简单入口」重构成美团式信息架构：顶部定位与搜索、4×2 业务金刚区、内容卡片流、底部五 Tab 带中间凸起 AI 按钮；同时把聊天页改为搜索优先的 AI 问答形态，配色全部跟随各校 theme_color 而非写死品牌蓝。
design:
  architecture:
    framework: vue
  styleKeywords:
    - 服务聚合
    - 高密度金刚区
    - 卡片流
    - 校色驱动
    - 大圆角轻投影
    - 凸起 AI 按钮
  fontSystem:
    fontFamily: PingFang-SC
    heading:
      size: 22px
      weight: 600
    subheading:
      size: 15px
      weight: 600
    body:
      size: 13px
      weight: 400
  colorSystem:
    primary:
      - "#1E5EFF"
      - "#1449D6"
      - "#00C2A8"
    background:
      - "#F4F6FB"
      - "#FFFFFF"
      - "#FAFBFE"
    text:
      - "#0B1220"
      - "#475569"
      - "#94A3B8"
      - "#FFFFFF"
    functional:
      - "#16A34A"
      - "#F59E0B"
      - "#EF4444"
      - "#E6EBF4"
todos:
  - id: theme-vars
    content: 建立 theme.ts 与 CSS 变量色板，改造 tailwind 品牌色并接入 loadMe
    status: completed
  - id: backend-badges
    content: 为首页增加 badges 聚合字段，新增聊天分组快捷问题接口
    status: completed
  - id: tabbar-ai
    content: 用 [skill:frontend-design] 实现五项底栏与凸起 AI 按钮，迁移 chat/messages 入布局
    status: completed
    dependencies:
      - theme-vars
  - id: home-shell
    content: 用 [skill:frontend-design] 重构首页顶栏、搜索胶囊、八宫格与进度卡
    status: completed
    dependencies:
      - theme-vars
      - backend-badges
  - id: home-feed
    content: 实现待办大卡、公告卡、热门问题卡与生活服务横滑卡
    status: completed
    dependencies:
      - home-shell
  - id: chat-rebuild
    content: 用 [skill:frontend-design] 重构聊天页搜索头、分组空态、卡片化回答与悬浮输入
    status: completed
    dependencies:
      - tabbar-ai
      - backend-badges
  - id: verify-e2e
    content: 用 [skill:playwright-cli] 验证六条主流程并修复暴露问题，两端构建回归
    status: completed
    dependencies:
      - home-feed
      - chat-rebuild
  - id: docs-ship
    content: 更新 H5 设计说明与文档，提交并推送到 Gitee
    status: completed
    dependencies:
      - verify-e2e
---

## 一、结论：功能已经够用，但还不到“直接给全校新生用”的程度

按四个维度打分（满分 100）：

| 维度 | 现状 | 评分 | 判定 |
| --- | --- | --- | --- |
| 功能完整度 | 报到主链路、扫码核销、选床、申请审批、消息、报表、AI 问答、多校租户全部具备，116 项测试通过 | 85 | 通过 |
| 安全与合规 | 文件签名网关、告知全文与版本校验、强制改密与旧令牌失效、院系数据收口 | 80 | 通过 |
| 部署可运行性 | compose、Nginx、证书、备份脚本**从未在真实服务器执行**，生产 PG+pgvector 未验证 | 30 | **不通过** |
| 容量与稳定性 | 只做过小规模压测，500 并发浏览与 50 并发问答未测，无监控告警 | 35 | **不通过** |
| 内容质量 | 知识库是 10 份模板化指南，不是学校真实手册；向量走本地哈希 | 40 | **不通过** |
| 现场兜底 | 无断网预案、无弱网重试、无纸质核销单、未做大屏投影验证 | 30 | **不通过** |

**一句话判断**：现在可以给一个院系做试点，或用于演示与评审；**不能直接承载全校新生**，因为“跑得起来”和“跑得住”都还没有证明。

## 二、时间窗的现实约束

2026 级迎新季（8 月底至 9 月中）已结束，当前日期是 10 月 22 日。因此本次上线目标只能是两种：

1. **面向 2027 级暑期**（时间充裕）：七项全做，能做成一套可复用的上线流程；
2. **面向春季转段或少量补报到**（时间紧）：只做部署硬化与容量验证，其余延后。

## 三、改进范围（七项，不新增任何业务功能）

| 编号 | 事项 | 解决的问题 | 性质 |
| --- | --- | --- | --- |
| P0-1 | 部署硬化 | 从没在真机跑过，PG 与 SQLite 方言差异未验证 | 阻塞 |
| P0-2 | 容量与可观测 | 不知道能扛多少人；出事只能靠用户投诉发现 | 阻塞 |
| P0-3 | 兼容与断网兜底 | 现场网络抖动时核销台会卡死，没有纸质兜底 | 阻塞 |
| P1-4 | 知识库与 AI 质量 | 模板文档答不准，语义检索能力弱 | 强烈建议 |
| P1-5 | 运营准备 | 没有值班分工、催办节奏与现场话术 | 强烈建议 |
| P1-6 | 数据演练 | 真实名单导入没试过，院系名称对不上会全员“未分配” | 强烈建议 |
| P2-7 | 上线演练与评审 | 没有彩排、回滚与 Go/No-Go 标准 | 上线前必做 |

## 四、预期效果

完成 P0 三项后，系统从“能演示”变成“能在真实服务器上跑、能证明承载上限、断网也不瘫”；完成 P1 三项后，从“功能齐”变成“答得准、接得住、导得进”；P2 完成后才允许按下上线按钮。


## 一、现状核查（已读代码确认，含一处修正）

| 项 | 确认结果 |
| --- | --- |
| 部署产物 | `deploy/` 下 7 个文件齐全（backup.sh、Dockerfile.web、healthcheck.sh、init-letsencrypt.sh、init.sql、nginx.conf、preflight.sh），但本机无 Docker，**从未实跑** |
| 生产数据库 | 本地默认 SQLite 降级；生产为 PostgreSQL 16 + pgvector，两套方言在 UUID、JSON、向量排序上行为不同 |
| 监控 | 代码中搜不到 sentry / prometheus / `/metrics`，只有 `/healthz` 与巡检脚本 |
| 限流 | `app/core/limiter.py` 的 `_client_key()`：带 Bearer 时按 token 分桶，否则按 `X-Forwarded-For` 首个 IP；阈值 240/分钟、问答 20/分钟 |
| 学校列表统计 | **修正上一轮判断**：`services/school_stats.py` 与 `public.py` 的 `public_schools` 都已是批量 GROUP BY，**不存在 N+1**。上一轮 50 并发 P95 609ms 更可能是 Windows + SQLite + 单 worker + dev 模式所致，需重新定位，不能预设结论 |
| 测试 | 116 项通过；两端 build 通过 |

## 二、技术方案

### P0-1 部署硬化

1. **PostgreSQL 方言验证**：新增 `scripts/pg_compat_check.sh`，用 compose 起 PG16+pgvector，设置 `DATABASE_URL` 后跑全量 pytest。重点验证：UUID 主键、JSON 字段默认值、`ORDER BY embedding`、`token_jti` 唯一约束。
2. **证书与反代复核**：`nginx.conf` 的 SSE 配置（`proxy_buffering off`、`X-Accel-Buffering: no`、`proxy_read_timeout` 至少 120s）、`client_max_body_size` 与 `MAX_UPLOAD_MB` 一致、`/uploads/` 已 `return 404`。
3. **备份恢复演练**：`backup.sh` 增加 `restore` 子命令与行数校验（学校数、新生数、切片数），演练流程写进 `deploy/RESTORE.md`。
4. **回滚**：镜像打 tag（`api:YYYYMMDD-HHMM`），回滚只需改 compose tag + `up -d`，目标 5 分钟内恢复。
5. **安全复查**：签名 URL 有效期、审计日志留存天数、日志脱敏（手机号、身份证、身份证照片路径不得进日志）。

### P0-2 容量与可观测

1. **最小监控集**（不引 Prometheus 依赖）：新增 `app/core/metrics.py`，进程内聚合请求耗时直方图、5xx 计数、慢请求（超过 500ms）样本，暴露 `GET /metrics`（文本格式，仅内网或带管理 token）。单 worker 足够；多 worker 时改为 Redis 计数。
2. **访问日志**：中间件记录 `method path status cost_ms school_id request_id`，慢请求单独采样，日志里不回显 payload。
3. **压测**：扩展 `backend/scripts/loadtest.py`，支持登录链路与 SSE 问答；场景 500 并发浏览、50 并发问答、20 并发抢床。逐项记录 P50/P95/P99、错误率、QPS。
4. **先定位再优化**：用 `EXPLAIN ANALYZE` 与访问日志定位真实瓶颈，再决定加索引、加缓存或调 worker 数。允许的优化：`/public/schools` 与首页聚合加 60s 进程内 TTL（建校、改校时失效）；`students(school_id, checkin_status)` 复合索引。
5. **限流调优**：公开接口（未登录）放宽到 600/分钟并加短缓存，避免学校机房 NAT 出口互相挤占；问答保持 20/分钟。

### P0-3 兼容与断网兜底

1. **兼容矩阵**：微信内置浏览器、iOS Safari、Android Chrome 各跑一遍登录、材料上传、选床、报到码。
2. **弱网**：Chrome DevTools 模拟 3G（400kbps、400ms RTT）与 5% 丢包，检查骨架屏、超时提示、重试按钮。
3. **断网核销**（关键设计）：核销台启动时把本校待核验名单缓存到 IndexedDB，断网时本地标记并把核销记录写入本地队列，恢复后按 `token_jti` 批量补传。**后端已具备幂等基础**：`checkin_scans.token_jti` 唯一约束，重复提交只会落一条，因此补传无需额外开关。
4. **纸质兜底**：导出当日核销名单 PDF（学号、姓名、院系、环节），断网时人工勾选，恢复后由管理员批量补录。
5. **大屏**：1920×1080 投影实测字号（最小 24px）与对比度（深色底、白字不低于 7:1）。

### P1-4 知识库与 AI 质量

1. 真实手册入库：本年度 PDF/Word 上传，旧版文档 `is_enabled=false`，保留可追溯。
2. FAQ 补到 50 条：高频 20 问（材料、缴费、宿舍、交通、资助）+ 长尾 30 条。
3. 真实 embedding：DeepSeek 无 embedding 接口，需接通义 `text-embedding-v3` 或智谱 `embedding-3`，改 `EMBEDDING_MODEL` 后 `index all` 重建。
4. 评测基线：用现有 `tests/rag_eval_v2.jsonl` 跑四组消融，目标 Recall@10 不低于 85%、拒答准确率不低于 70%、首字延迟不超过 3s。
5. 兜底话术：涉政、涉个人隐私、超范围问题统一回复并给出人工渠道。

### P1-5 运营准备

值班表（大屏盯数、核销台、材料审核、绿色通道审批四人四岗）、催办节奏（报到前 7、3、1 天各一轮）、现场 SOP 四类场景话术（异常学号、材料缺失、宿舍争议、绿色通道）。

### P1-6 数据演练

真实名单先导 10 条再全量；校验报告列出学号重复、院系不存在、专业不匹配、宿舍楼不存在、身份证格式错误；同学号重跑验证不新增。

### P2-7 上线演练

50 人模拟报到彩排（含并发选床与扫码核销）、回滚演练、`docs/06` 逐项签字、Go/No-Go 判定。

## 三、上线门禁

```mermaid
flowchart LR
  A[P0-1 部署硬化] --> D{门禁}
  B[P0-2 压测达标] --> D
  C[P0-3 兼容与兜底] --> D
  D -->|全绿| E[P1 内容与运营]
  D -->|有红| F[修复后重跑]
  E --> G[P2 彩排与评审]
  G --> H[Go / No-Go]
```

门禁标准（必须同时满足）：部署成功且 `/readyz` 的 `database=true`；PG 下 116 项测试全绿；500 并发浏览 P95 不超过 800ms、错误率不超过 0.5%；50 并发问答首字延迟不超过 5s；备份恢复行数一致；断网核销演练通过。

## 四、目录与文件

```
backend/app/core/metrics.py                    # [NEW] 进程内指标聚合（耗时直方图/5xx/慢请求）
backend/app/middleware/observability.py        # [NEW] 访问日志与慢请求采样，含 request_id
backend/app/api/v1/system_metrics.py           # [NEW] GET /metrics（内网或管理 token）
backend/app/main.py                            # [MODIFY] 挂载中间件与指标路由
backend/scripts/loadtest.py                    # [MODIFY] 支持登录链路与 SSE 问答场景
backend/scripts/pg_compat_check.sh             # [NEW] 起 PG 跑全量测试，验证方言差异
deploy/backup.sh                               # [MODIFY] 增加 restore 子命令与行数校验
deploy/nginx.conf                              # [MODIFY] 复核 SSE、gzip、上传大小、/uploads 404
deploy/RESTORE.md                              # [NEW] 备份恢复演练步骤
admin-web/src/views/CheckinView.vue            # [MODIFY] 离线名单缓存、断网标记、恢复后批量补传
admin-web/src/lib/offline.ts                   # [NEW] IndexedDB 队列与重放
h5-web/src/views/CheckinCodeView.vue           # [MODIFY] 弱网重试与离线提示
docs/14-上线就绪评审.md                         # [NEW] 评分表、门禁标准、Go/No-Go 记录
docs/15-断网与降级预案.md                       # [NEW] 核销离线、纸质兜底、AI 降级
docs/16-值班与现场SOP.md                       # [NEW] 四人四岗、四类场景话术、催办节奏
docs/17-容量与压测报告.md                       # [NEW] 基线数据、瓶颈分析、承载上限
```

## 五、实施要点（避免返工）

**不要预设瓶颈**：上一轮把学校列表判为 N+1 是误判，代码里已是批量 GROUP BY。优化前必须先用访问日志与 `EXPLAIN ANALYZE` 拿到证据，否则容易改错地方。

**数据库方言**：`token_jti` 唯一约束、`JSON` 默认值、UUID 比较在 SQLite 与 PG 上表现不同。必须在 PG 上重跑，而不是“本地绿了就算过”。

**离线补传的正确性**：以 `token_jti` 作为幂等键，重复提交只会落一条；补传要按时间戳升序，避免后补的记录覆盖先到的状态。

**限流分桶**：公开接口按 IP，学校机房 NAT 会让几百人共享一个出口，必须放宽或加短缓存，否则报到当天首页会被自己人打 429。

**日志与隐私**：慢请求日志只记路径、耗时与状态码；不得打印 token、身份证、手机号、材料 URL。

**回归**：116 项测试保持全绿；H5 与 admin-web 构建零错误；改动集中在中间件、脚本与核销页，不动业务流程。

**工作量**：P0-1 约 2 天（含等待服务器）、P0-2 约 3 天、P0-3 约 3 天、P1 三项约 5 天、P2 约 2 天，合计约 3 周，需与学校侧配合的时间另计。

## 六、必须由你在真实环境完成的部分

| 事项 | 原因 |
| --- | --- |
| 服务器部署与证书签发 | 本机无 Docker，无法代跑 |
| 500 并发压测 | 需要目标服务器的真实网络与磁盘 |
| 微信、iOS 真机验证 | 需要真实设备 |
| 学校本年度手册入库 | 涉及内部资料，无法代采 |
| 真实新生名单导入 | 个人隐私数据，不能进入本仓库 |


## SubAgent

- **code-explorer**
  - Purpose: 复核全仓是否还有绕过租户上下文的查询、未走签名网关的文件读取、裸 SQL 与缺失索引的列表查询，产出逐条带文件行号的上线风险清单
  - Expected outcome: 一份可逐项核销的风险清单（路径、行号、风险类型、建议改法），作为 P0-1 安全复查的输入

## Skill

- **playwright-cli**
  - Purpose: 在 375px 与 1440px 两种视口下走查登录、材料上传、选床、报到码、扫码核销五条主链路，并模拟弱网与断网状态验证兜底提示
  - Expected outcome: 五条链路的通过记录与截图；弱网下骨架屏、超时提示、断网队列标记逐项留证

- **docx**
  - Purpose: 把上线就绪评分表、Go/No-Go 门禁标准与逐项检查单导出为 Word，供学校签字归档
  - Expected outcome: 一份带评分表与签字栏的《上线就绪评审表》Word 文档，数字与 docs/14 一致
