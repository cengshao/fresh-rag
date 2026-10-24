"""答案可回答性判定：先看片段里有没有答案，再决定要不要生成。

阈值只能区分「相关 / 不相关」，区分不了「相关但没有答案」：
问「校长是谁」时，报到流程片段的分也不算低，模型会照着它硬编一段。
这里的判定串在检索之后、生成之前：

1. 没有命中 → ``empty_hits``
2. 最高分低于阈值 → ``low_score``
3. 最高分很高 → 直接放行（避免同义改写被误拒）
4. 中间地带看查询实词覆盖率，覆盖不足 → ``query_term_miss``

真实模型接入后可在此基础上叠加一次「片段是否包含答案」的模型自检，
当前 mock provider 下只走规则路径，保证离线可复现。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from app.core.config import settings
from app.rag.provider import tokenize
from app.rag.reranker import RankedHit

# 「泉州师范学院的校长是谁」里的校名会在每个片段中出现，必须先摘掉再算覆盖率
_ORG_PATTERN = re.compile(r"[\u4e00-\u9fa5]{2,10}?(?:大学|学院|学校)")

# 疑问句里的高频虚词：参与覆盖计算会把所有问题都拉成「可回答」
_STOP_TOKENS = frozenset(
    {
        "什么", "怎么", "怎样", "如何", "多少", "多久", "多大", "哪里", "哪个", "哪些",
        "是谁", "是否", "可以", "需要", "应该", "请问", "我们", "你们", "他们", "学校",
        "今年", "现在", "时候", "一下", "告诉", "知道", "有没", "没有", "这个", "那个",
        "为什", "么样", "是不", "不是",
    }
)

# 只拿前几条做判定，既控制开销也避免长尾噪声把覆盖率抬高
MAX_JUDGE_HITS = 3


@dataclass(frozen=True)
class AnswerabilityDecision:
    answerable: bool
    reason: str
    top_score: float
    coverage: float
    covered_terms: tuple[str, ...] = ()
    missing_terms: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _terms(text: str) -> set[str]:
    return {t for t in tokenize(text) if len(t) >= 2 and t not in _STOP_TOKENS}


def strip_org_names(question: str, school_name: str = "") -> str:
    """去掉问题里的学校名，避免校名把覆盖率抬到「可回答」。"""
    text = question.replace(school_name, " ") if school_name else question
    return _ORG_PATTERN.sub(" ", text)


# 「XX 的校长是谁 / 图书馆在哪 / 学费是多少」——被问对象是具体实体
_ENTITY_QUESTION = re.compile(
    r"的\s*([\u4e00-\u9fa5]{1,6})\s*(?:是谁|叫什么|是什么|是哪个|在哪|在哪里|多少钱|多少|多大|多久)"
)


def _unknown_entity(question: str, school_name: str, text_terms: set[str]) -> str:
    """被问对象在片段里完全找不到时返回该实体名。"""
    match = _ENTITY_QUESTION.search(strip_org_names(question, school_name))
    if not match:
        return ""
    entity = match.group(1).strip()
    if not entity:
        return ""
    entity_terms = _terms(entity)
    if not entity_terms:
        return ""
    return "" if entity_terms <= text_terms else entity


def judge_answerability(
    question: str,
    hits: list[RankedHit],
    *,
    school_name: str = "",
    threshold: float | None = None,
    coverage_threshold: float | None = None,
    high_confidence: float | None = None,
) -> AnswerabilityDecision:
    """返回是否作答以及理由，供 chat_service 与评测共用。"""
    th = settings.SCORE_THRESHOLD if threshold is None else threshold
    min_coverage = settings.RAG_ABSTAIN_COVERAGE if coverage_threshold is None else coverage_threshold
    high = settings.RAG_HIGH_CONFIDENCE if high_confidence is None else high_confidence

    if not hits:
        return AnswerabilityDecision(False, "empty_hits", 0.0, 0.0)

    top_score = round(float(hits[0].rerank_score or 0.0), 4)
    if top_score < th:
        return AnswerabilityDecision(False, "low_score", top_score, 0.0)

    query_terms = _terms(strip_org_names(question, school_name))
    if not query_terms:
        # 全是虚词（如「怎么办」），没有可校验的实词，交给模型按上下文作答
        return AnswerabilityDecision(True, "no_content_terms", top_score, 1.0)
    if len(query_terms) <= 1:
        # 只剩一个词时覆盖率没有统计意义，宁可放行也不误拒
        return AnswerabilityDecision(
            True, "insufficient_query_terms", top_score, 0.0, tuple(sorted(query_terms))
        )

    text_terms: set[str] = set()
    for hit in hits[:MAX_JUDGE_HITS]:
        text_terms |= _terms(f"{hit.heading} {hit.content}")

    covered = query_terms & text_terms
    missing = query_terms - text_terms
    coverage = round(len(covered) / len(query_terms), 4)
    covered_terms = tuple(sorted(covered))
    missing_terms = tuple(sorted(missing))

    # 强信号：「XX 的校长是谁」这类提问对象在语料里根本不存在。
    # 需要它是因为「校长」的检索分同样能到 0.82，光看分数拦不住。
    unknown = _unknown_entity(question, school_name, text_terms)
    if unknown:
        return AnswerabilityDecision(
            False, "unknown_entity", top_score, coverage, covered_terms, missing_terms
        )

    # 兜底：分数不高又完全没有词面命中，说明是碰巧召回
    if top_score < high and coverage < min_coverage:
        return AnswerabilityDecision(
            False, "query_term_miss", top_score, coverage, covered_terms, missing_terms
        )
    reason = "high_score" if top_score >= high else "covered"
    return AnswerabilityDecision(
        True, reason, top_score, coverage, covered_terms, missing_terms
    )
