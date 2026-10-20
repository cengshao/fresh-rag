# 04 · RAG 方案与评测

## 1. 为什么迎新场景需要 RAG

迎新问答有三个特点：**答案在文档里**（手册、通知、办事指南）、**口径必须准确**（材料、时间、地点写错会让学生白跑）、**问题高度集中**（材料、宿舍、缴费、交通四类占八成）。因此不适合让模型自由发挥，必须「检索 → 约束生成 → 给引用」。

## 2. 写入链路（Indexing）

```
上传 → 校验类型/大小 → 落盘 → 记录 checksum → 后台任务
      → 解析 → 清洗 → 结构化切块 → 批量 Embedding → 写 chunk (+向量) → 回写状态
```

| 环节 | 实现 | 说明 |
| --- | --- | --- |
| 解析 | `rag/loader.py` | PDF 按页（pypdf）、Word 按标题层级 + 表格（python-docx）、Excel 按行转「列名：值」（openpyxl）、CSV 自动 UTF-8/GBK、HTML 正文提取（BeautifulSoup） |
| 清洗 | 去页眉页脚、去纯页码行、空白归一 | 页码噪声会显著降低召回质量 |
| 切块 | `rag/splitter.py` | 目标 700 字、重叠 80 字；同标题下小段先合并，超长按句切分；保留**标题路径**与页码 |
| 向量化 | `rag/provider.py` | 批量 16 条/次；DashScope `text-embedding-v3`（1024 维） |
| 去重 | `sha256` 校验值 | 同校区重复内容直接拒绝，避免切片重复污染召回 |
| 幂等 | 按文档粒度「先删后插」，单事务 | 重建索引不会出现半成品数据 |
| 兜底 | `app/worker.py` | 周期性扫 `pending/failed` 文档重试，进程重启不丢任务 |

**切块为什么按标题路径切**：新生手册常见「报到时间 / 材料准备 / 现场流程」多级标题，把 `材料准备 > 证件` 作为 `heading` 存进切片，既能提升检索命中，也便于回答时给出「见《手册》材料准备章节」。

## 3. 检索链路（Retrieval）

```
问题 → Embedding → 向量召回 top30 ┐
     → 分词/关键词召回 top30     ┴→ RRF 融合 → 重排 top8 → 阈值过滤 → Prompt
```

| 阶段 | 参数 | 说明 |
| --- | --- | --- |
| 向量召回 | `RETRIEVE_VECTOR_TOP_K=30`，余弦距离，HNSW `ef_search=40` | 语义相近但用词不同的问法靠这一路 |
| 关键词召回 | `RETRIEVE_KEYWORD_TOP_K=30`，中文 bigram + 词面覆盖率 | 专有名词（「绿色通道」「启明苑」）靠这一路 |
| RRF 融合 | `score = Σ 1/(60 + rank)` | 无需归一化两路分数量纲，工程上最稳 |
| 重排 | `0.45×向量 + 0.40×词面重叠 + 0.15×关键词`，标题命中 +0.08 | 本地可解释重排，不依赖外部 rerank 服务 |
| 阈值 | `SCORE_THRESHOLD=0.18` | 低于阈值视为未命中，走 FAQ 兜底 |
| 缓存 | 向量矩阵按校区常驻内存（Python 后端） | 万级切片单次检索 < 50ms |

**中文全文检索的现实取舍**：PostgreSQL 的 `tsvector` 需要 `zhparser`/`jieba` 分词插件，很多托管实例不提供。因此关键词路改为「SQL LIKE 粗筛 + Python 词面打分」，牺牲少量精度换来零插件依赖；向量路仍由 pgvector 承担。

## 4. 生成链路（Generation）

```
系统提示词（角色 + 6 条硬约束 + 参考资料）
  + 最近 3 轮对话（截断 1500 字）
  + 当前问题
  → 流式生成 → 落库（回答 + 引用 + 耗时 + 模型 + 是否兜底）
```

提示词关键约束（`rag/prompt.py`）：

1. 只能依据参考资料作答，不得编造政策、金额、时间、地点
2. 引用处标注 `[n]`，编号与参考资料一致
3. 资料不足时明确说明「资料中未提及」并给出辅导员/热线兜底
4. 面向手机端：短段落、可用短列表
5. 关键信息必须给具体地点与时间
6. 不输出参考资料之外的网址与电话

**兜底策略**：无命中时不调用大模型编答案，直接返回固定话术 + 相关 FAQ（按问题词匹配 `faqs.keywords`），避免「一本正经地胡说」。

## 5. Provider 抽象

```python
class LLMProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
    async def chat_stream(self, messages: list[dict[str, str]], **kwargs) -> AsyncIterator[str]: ...
```

| 实现 | 用途 |
| --- | --- |
| `OpenAICompatProvider` | 通义 / DeepSeek / 智谱 / OpenAI 共用一套兼容协议，改 `LLM_BASE_URL` 即可切换 |
| `MockProvider` | 无密钥：字符 n-gram 特征哈希生成 1024 维向量 + IDF 加权抽取式回答，保证离线跑通全链路与单测 |

切换厂商只需改 `LLM_PROVIDER` 与 `LLM_API_KEY`；切换 Embedding 模型后**必须重建索引**（向量空间不兼容）。

## 6. 评测

评测集 `backend/tests/rag_eval.jsonl`（JSON Lines）：

```json
{"question": "报到需要带哪些材料？", "expected_keywords": ["录取通知书"], "relevant_docs": ["2026级新生报到手册"]}
```

指标：

- **Recall@K**：前 K 条召回中是否包含相关文档
- **MRR**：首个相关文档排名的倒数均值
- **关键词命中率**：召回片段拼接后是否覆盖全部期望关键词（近似「答得出来」）

运行：

```bash
cd backend
python -m app.cli evaluate --dataset tests/rag_eval.jsonl
```

当前基线（mock provider，10 条样本）：

```
样本数        : 10
Recall@K      : 100.00%
MRR           : 0.850
关键词命中率  : 100.00%
平均检索耗时  : 6 ms
零召回样本    : 0
```

> 说明：mock 向量是词面哈希，Recall 高不代表语义强；接入真实 Embedding 后建议扩到 50–100 条样本，并补「同义改写」「跨文档推理」「应拒答」三类负样本。

## 7. 调参手册

| 现象 | 排查顺序 | 调整 |
| --- | --- | --- |
| 该答的答不出（零召回） | 管理端「召回片段」是否为 0 | 降 `SCORE_THRESHOLD`；确认文档状态 `ready`；检查切块是否过碎 |
| 答非所问 | 看 top1 是否相关 | 提高词面权重或减小 `CHUNK_SIZE`；补充 FAQ |
| 回答太笼统 | 看引用片段是否过短 | 增大 `CHUNK_SIZE` 到 900；重叠提到 120 |
| 编造内容 | 看引用是否为空 | 提高阈值；强化提示词中的「不得编造」；开启兜底 |
| 首字慢 | 看 `latency_ms` 与模型耗时 | 降 `top_k`、`rerank_top_n`；换更快的模型；开启 FAQ 直答 |
| 切片语义断裂 | 查看切片预览 | 检查源文档标题层级；扫描件先 OCR |

## 8. 成本控制

- Embedding 只在写入时调用，查询仅 1 次（问题很短）
- 上下文限 8 片、每片 ≤ 700 字，单次回答输入约 3–5k token
- 高频问题由 FAQ 兜底，减少模型调用
- 会话历史仅取最近 3 轮，避免上下文膨胀
