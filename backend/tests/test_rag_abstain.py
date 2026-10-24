"""可回答性判定：相关但无答案时必须拒答，真有答案时不能误拒。

回归背景：`results/ablation-table.md` 显示拒答准确率为 0%——
「校长是谁」会拿报到流程片段拼出一段回答。
"""

from __future__ import annotations

import uuid

from app.rag.answerability import judge_answerability
from app.rag.reranker import RankedHit

REPORT_TEXT = (
    "新生报到流程：9 月 5 日至 7 日，携带录取通知书与身份证到南门报到点核验，"
    "领取校园卡与宿舍钥匙。报到点开放时间 7:30-20:00。"
)
TIME_TEXT = "报到时间：9 月 5 日 7:30 至 20:00，地点在南门广场新生接待总站。"


def make_hit(content: str, score: float, heading: str = "") -> RankedHit:
    return RankedHit(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title="2026 级新生报到手册",
        content=content,
        heading=heading,
        page_no=1,
        vector_score=0.6,
        keyword_score=0.3,
        rrf_score=0.02,
        rerank_score=score,
    )


def test_empty_hits():
    decision = judge_answerability("校长是谁", [])
    assert decision.answerable is False
    assert decision.reason == "empty_hits"
    assert decision.top_score == 0.0


def test_low_score_rejected():
    decision = judge_answerability("校长是谁", [make_hit(REPORT_TEXT, 0.05)], threshold=0.18)
    assert decision.answerable is False
    assert decision.reason == "low_score"


def test_unrelated_question_rejected():
    """分数中等（能过阈值）但片段里根本没有「校长」相关信息。"""
    decision = judge_answerability(
        "校长是谁",
        [make_hit(REPORT_TEXT, 0.42)],
        threshold=0.18,
        coverage_threshold=0.34,
        high_confidence=0.55,
    )
    assert decision.answerable is False
    assert decision.reason == "query_term_miss"
    assert decision.coverage < 0.34
    assert "校长" in decision.missing_terms


def test_school_name_does_not_count_as_coverage():
    """校名在每篇文档里都有，不能拿它把「XX大学的校长是谁」算成可回答。"""
    decision = judge_answerability(
        "泉州师范学院的校长是谁",
        [make_hit(REPORT_TEXT, 0.42, heading="泉州师范学院新生报到指南")],
        school_name="泉州师范学院",
        threshold=0.18,
        coverage_threshold=0.34,
        high_confidence=0.55,
    )
    assert decision.answerable is False
    assert decision.reason in {"unknown_entity", "query_term_miss"}


def test_covered_question_answered():
    decision = judge_answerability(
        "报到时间是什么时候",
        [make_hit(TIME_TEXT, 0.42, heading="报到时间")],
        threshold=0.18,
        coverage_threshold=0.34,
        high_confidence=0.55,
    )
    assert decision.answerable is True
    assert decision.reason == "covered"
    assert decision.coverage >= 0.34


def test_high_score_still_requires_some_coverage():
    """0.82 的高分也可能只是「校名撞上了」，不能无条件放行。"""
    decision = judge_answerability(
        "泉州师范学院的校长是谁",
        [make_hit(REPORT_TEXT, 0.82, heading="泉州师范学院新生报到指南")],
        school_name="泉州师范学院",
        threshold=0.18,
        coverage_threshold=0.34,
        high_confidence=0.55,
    )
    assert decision.answerable is False
    assert decision.reason in {"unknown_entity", "query_term_miss"}


def test_high_score_with_partial_coverage_answered():
    """同义改写导致覆盖率不高，但确有命中词时不应误拒。"""
    decision = judge_answerability(
        "几号可以到校办理入学",
        [make_hit(REPORT_TEXT + " 入学手续在报到点办理。", 0.72)],
        threshold=0.18,
        coverage_threshold=0.34,
        high_confidence=0.55,
    )
    assert decision.answerable is True
    assert decision.reason == "high_score"
    assert decision.coverage > 0


def test_short_question_is_not_rejected():
    """虚词太多或实词太少时无法判断，宁可放行也不误拒。"""
    decision = judge_answerability("怎么办", [make_hit(REPORT_TEXT, 0.3)])
    assert decision.answerable is True
    assert decision.reason in {"no_content_terms", "insufficient_query_terms"}


def test_decision_is_serializable():
    decision = judge_answerability("校长是谁", [make_hit(REPORT_TEXT, 0.42)])
    data = decision.as_dict()
    assert set(data) == {
        "answerable",
        "reason",
        "top_score",
        "coverage",
        "covered_terms",
        "missing_terms",
    }
    assert isinstance(data["covered_terms"], tuple)
