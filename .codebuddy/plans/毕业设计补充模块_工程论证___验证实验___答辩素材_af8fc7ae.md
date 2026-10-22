---
name: 毕业设计补充模块：工程论证 + 验证实验 + 答辩素材
overview: 在已完成的多校迎新系统之上，按"工程设计为主、实验作验证"的论文定位补齐四类能力：真实模型与可复现评测基建、隔离与并发的可证明性测试、性能与可用性验证、论文图表与答辩素材自动生成，使现有 111 项测试与 8 份文档可直接支撑毕业设计。
todos:
  - id: retrieval-config
    content: 新增检索开关 RetrievalConfig，默认行为不变并补回归用例
    status: completed
  - id: real-llm-fallback
    content: 接入真实模型与熔断式降级，重建索引并记录耗时
    status: completed
    dependencies:
      - retrieval-config
  - id: eval-dataset
    content: 评测集扩至 60 条分层样本，新增拒答与引用命中指标
    status: completed
    dependencies:
      - real-llm-fallback
  - id: ablation-report
    content: 实现四组消融实验运行器，结果落盘并生成 Markdown 表
    status: completed
    dependencies:
      - eval-dataset
  - id: isolation-matrix
    content: 用 [subagent:code-explorer] 枚举端点，生成越权矩阵并补齐断言
    status: completed
  - id: concurrency-proof
    content: 实现抢床、核销、已读三类并发唯一性测试与报告
    status: completed
    dependencies:
      - isolation-matrix
  - id: perf-usability
    content: 编写压测脚本，用 [skill:playwright-cli] 执行可用性任务清单与 SUS
    status: completed
    dependencies:
      - concurrency-proof
  - id: paper-artifacts
    content: 产出 ADR、图表、答辩卡，用 [skill:docx] 导出 Word 实验报告
    status: completed
    dependencies:
      - ablation-report
      - perf-usability
  - id: regression-ship
    content: 回归全部测试，更新文档并在 Gitee 记录实验可复现步骤
    status: completed
    dependencies:
      - paper-artifacts
---

## 产品概述

在已完成的多校迎新系统（13 所学校、111 项测试、8 份文档）基础上，补齐四类“毕设支撑模块”，把已有工程能力转化为**可验证、可复现、可写进论文**的证据链。论文定位为工程设计型，实验只做验证，不追求 RAG 研究创新。

## 核心功能

### A. 真实模型与评测基建

- 接入 DashScope / DeepSeek 真实链路，环境变量切换；网络异常时自动回退 mock，保证答辩现场断网也能演示
- 索引重建并记录每校耗时与切片数，作为“索引成本”数据
- 评测集从 10 条扩到 60 条，分五层：事实型 30、同义改写 10、跨文档 5、应拒答 10、长尾 5
- 指标新增“拒答准确率”与“引用命中率”，结果落盘 JSON + Markdown 表，可复现

### B. 工程论证（论文主线）

- 越权测试矩阵自动生成：资源类型 × 操作 × 角色，断言跨校一律 404、缺学校头 400、越权写 403，输出覆盖矩阵
- 并发正确性测试：20 并发抢同一床位仅 1 成功、同 jti 重复核销仅 1 条落库、并发已读不产生重复记录
- 架构决策记录：6 条关键决策按“问题—备选—选择—代价—验证方式”成文，直接作为答辩讲稿

### C. 性能与可用性验证

- 四个核心接口在 50 / 100 并发下的 P50 / P95 / P99、错误率、QPS
- 10 人任务清单走查（登录、填信息、传材料、选床、看报到码）与 SUS 问卷打分

### D. 论文与答辩素材

- 4 张图（架构、租户隔离时序、RAG 链路、床位并发）、4 张表（消融、隔离矩阵、并发、性能）
- 10 分钟演示脚本与 5 张“为什么这么做”答辩卡
- 实验报告可导出 Word，便于直接并入论文

## 边界

- 不重写既有 provider、retriever、evaluator、tenant、dorm、checkin，只加开关、运行器与报告生成
- 不引入 PyTorch 或本地向量模型（已有 API Key）
- 实验章节控制在论文一章内，不为做实验改架构
- 新增测试默认不走网络，真实模型用例用 marker 隔离

## 技术栈

沿用现有技术栈，不新增运行时依赖：

| 层次 | 现状 | 本次变更 |
| --- | --- | --- |
| 后端 | Python 3.11 + FastAPI + SQLAlchemy 2.0 async | 增加实验运行器与报告生成 |
| 模型 | `rag/provider.py` 已有 dashscope / deepseek / zhipu / openai 兼容实现 | 增加失败回退与调用计量 |
| 检索 | `rag/retriever.py` 已有 RRF 融合、`apply_threshold` 参数 | 增加关键词召回与重排开关（消融用） |
| 评测 | `rag/evaluator.py` 输出 Recall@K / MRR / 关键词命中 / 耗时 | 扩展分层标签、拒答与引用指标 |
| 压测 | 无 | 脚本调用 `hey`，结果解析为 JSON |
| 文档 | Markdown | 增加 docx 导出 |


## 实现方案

### 关键决策

**1. 消融靠“开关”而不是“复制代码”**
现有 `retrieve()` 关键词召回与重排是写死的，无法关掉。新增可选参数 `RetrievalConfig`（`use_keyword` / `use_rerank` / `apply_threshold`），默认值等价于当前行为，保证既有 111 项测试与线上表现不变。消融实验通过四组配置跑同一数据集：

| 组 | 配置 | 验证什么 |
| --- | --- | --- |
| B1 | `use_keyword=False, use_rerank=False` | 纯向量基线 |
| B2 | `use_keyword=True, use_rerank=False` | RRF 融合增益 |
| B3 | `use_keyword=True, use_rerank=True, apply_threshold=False` | 重排增益 |
| B4 | 全开 | 阈值兜底对“应拒答”样本的作用 |


**2. 回退不是 try/except 兜底，而是“熔断式降级”**
真实模型调用失败（超时、401、限流）时，单次请求降级到 mock 回答，并在响应 meta 里带 `degraded=true` 与原因，前端显示“当前为离线回答”。连续 3 次失败后进入 60 秒冷却，避免每次请求都等超时。这样答辩现场断网也不会白屏。

**3. 隔离矩阵是“生成”的，不是“手写”的**
用 `code-explorer` 枚举所有 admin / student 路由与其资源类型，生成“资源 × 操作 × 角色”组合表；每个组合用测试客户端执行一次，结果写回矩阵（通过 / 失败 / 未覆盖）。未覆盖项显式列出，避免论文里出现“应该覆盖了”的模糊表述。

**4. 并发测试用“真并发 + 断言唯一性”**
抢床用 `asyncio.gather` 并发 20 个请求，断言成功数等于 1、冲突数等于 19；核销用同一 jti 并发 5 次，断言 `checkin_scans` 只增 1 条。这类断言比“跑通一次”更有说服力，且可重复执行。

**5. 所有结果落盘，图表由脚本生成**
评测、并发、压测都输出 `results/*.json`，再由一个 `report.py` 统一生成 Markdown 表。论文里的数字从文件读，不手抄，避免改代码后表格过期。

### 数据流

```mermaid
flowchart LR
  DS[60 条评测集] --> RUN[实验运行器]
  CFG[四组检索配置] --> RUN
  RUN --> JSON[results/*.json]
  MAT[隔离矩阵生成器] --> JSON
  CON[并发测试] --> JSON
  PERF[压测脚本] --> JSON
  JSON --> REP[报告生成器]
  REP --> MD[Markdown 表]
  REP --> DOCX[Word 实验报告]
```

### 目录结构

```
d:/桌面/高校迎新/
├── backend/app/rag/
│   ├── config.py                  # [NEW] RetrievalConfig：use_keyword / use_rerank / apply_threshold
│   ├── retriever.py               # [MODIFY] 接受 config，关键词召回与重排可关；默认行为不变
│   ├── evaluator.py               # [MODIFY] 支持分层标签、拒答准确率、引用命中率、结果落盘
│   └── provider.py                # [MODIFY] 熔断式降级、调用耗时与 token 计量
├── backend/app/experiments/
│   ├── ablation.py                # [NEW] 四组配置批量跑同一数据集
│   ├── isolation_matrix.py        # [NEW] 资源×操作×角色矩阵生成与断言
│   ├── concurrency.py             # [NEW] 抢床 / 核销 / 已读并发一致性测试
│   └── report.py                  # [NEW] 由 results/*.json 生成 Markdown 与 docx
├── backend/app/cli.py             # [MODIFY] 新增 experiment 子命令（ablation/matrix/concurrency/report）
├── backend/tests/rag_eval_v2.jsonl # [NEW] 60 条分层评测集
├── backend/tests/test_experiments.py # [NEW] 开关默认行为、矩阵断言、并发唯一性
├── backend/scripts/loadtest.py    # [NEW] 压测封装（调用 hey，解析输出为 JSON）
├── backend/scripts/usability.py   # [NEW] 可用性任务清单与 SUS 计分
├── results/                       # [NEW] 实验结果（JSON + Markdown，进版本库便于复现）
├── docs/09-隔离测试矩阵.md         # [NEW] 论文安全性验证章节素材
├── docs/10-架构决策记录.md         # [NEW] 6 条 ADR
├── docs/11-性能与可用性测试.md      # [NEW] 压测与用户测试
├── docs/12-答辩脚本与素材.md        # [NEW] 演示脚本、答辩卡、图表索引
└── README.md                      # [MODIFY] 增加实验与复现命令
```

### 关键代码结构

```python
@dataclass(frozen=True)
class RetrievalConfig:
    """消融实验开关；默认值必须等价于当前线上行为。"""
    use_keyword: bool = True
    use_rerank: bool = True
    apply_threshold: bool = True
    top_k: int | None = None

async def retrieve(
    db, query: str, school_id, campus_id=None, *,
    config: RetrievalConfig | None = None,
) -> tuple[list[RankedHit], dict]:
    """config 为 None 时等价于全开，保证既有调用与测试不受影响。"""
```

```python
@dataclass
class EvalCase:
    question: str
    expected_keywords: list[str] = field(default_factory=list)
    relevant_docs: list[str] = field(default_factory=list)
    layer: str = "fact"        # fact / paraphrase / cross_doc / abstain / tail
    should_abstain: bool = False
```

### 实施要点

**兼容性**

- `retrieve()` 新增参数必须关键字传参且默认 `None`，否则会波及 `chat_service`、`evaluator`、`admin/knowledge` 三处调用
- `EvalCase` 新增字段带默认值，旧 `rag_eval.jsonl` 仍可读，保证 `pytest` 与既有 CLI 不炸

**回退的边界**

- 只对“模型调用失败”降级，不对“检索为空”降级（后者是业务兜底，两者不能混为一谈）
- 降级必须写日志并带 `degraded` 标记，否则论文里无法统计“真实模型可用率”

**隔离矩阵的坑**

- 平台超管访问租户接口缺 `X-School-Id` 是 400 而非 404，矩阵要单独一列，不能与越权混在一起断言
- 停用学校的 admin 与 student 是 403，也要单列
- 矩阵要覆盖“改 URL 中的 id”这种最典型的越权方式，而不只是“用 A 校 token 查 A 校”

**并发测试的坑**

- SQLite 下并发写会锁库，测试需用文件库并设置 `timeout`，否则出现 `database is locked` 会误判为业务失败
- 断言“恰好 1 条成功”时要用 `rowcount` 而不是捕获异常数量

**性能**

- 压测前先 `index all`，否则检索耗时里混着“未建索引”的异常路径
- 100 并发下 P95 若明显劣化，先看 embedding 外部调用耗时占比，再决定是否加缓存，不要直接改架构

**可观测性**

- 每次实验写一条汇总日志：配置、模型名、样本数、指标值、耗时，便于论文复现时对齐
- `results/` 文件名带时间戳与配置名，避免覆盖历史结果

**工作量**

- A 约 2 天，B 约 4 天，C 约 2 天，D 约 2 天；含数据核对与报告打磨，总计 2 周左右，留有 4 周缓冲

## Agent Extensions

### SubAgent

- **code-explorer**
- Purpose: 枚举所有 admin / student 路由及其资源类型与权限依赖，产出“资源 × 操作”清单，作为越权矩阵的输入，避免手写遗漏
- Expected outcome: 一份按资源归类的端点清单（路径、方法、所需权限、所属租户层级），矩阵生成器据此自动组装并断言

### Skill

- **playwright-cli**
- Purpose: 执行可用性测试的 5 步任务清单（登录、填信息、传材料、选床、看报到码），记录每步耗时与失败点，并产出答辩演示所需的截图
- Expected outcome: 10 人次任务完成率与耗时表、SUS 问卷结果、演示用截图集

- **docx**
- Purpose: 将实验报告（消融、隔离矩阵、并发、性能四张表）导出为 Word，便于直接并入论文
- Expected outcome: 一份带标题层级与表格样式的实验章节草稿，数字与 results 目录一致