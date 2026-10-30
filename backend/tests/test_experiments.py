"""实验基建测试：检索开关的默认等价性、评测集完整性与指标计算。"""

from __future__ import annotations

from pathlib import Path

from app.rag.config import ABLATION_PRESETS, DEFAULT_CONFIG, RetrievalConfig
from app.rag.evaluator import load_dataset

EVAL_SET = Path(__file__).parent / "rag_eval_v2.jsonl"


def test_default_config_equals_previous_behaviour():
    """默认配置必须全开，否则会悄悄改变线上问答质量。"""
    assert DEFAULT_CONFIG.use_keyword is True
    assert DEFAULT_CONFIG.use_rerank is True
    assert DEFAULT_CONFIG.apply_threshold is True
    assert DEFAULT_CONFIG.use_abstain is True
    assert DEFAULT_CONFIG.min_score is None


def test_ablation_presets_are_progressive():
    assert ABLATION_PRESETS["B1_vector_only"].use_keyword is False
    assert ABLATION_PRESETS["B2_plus_keyword"].use_keyword is True
    assert ABLATION_PRESETS["B2_plus_keyword"].use_rerank is False
    assert ABLATION_PRESETS["B3_plus_rerank"].use_rerank is True
    assert ABLATION_PRESETS["B3_plus_rerank"].apply_threshold is False
    assert ABLATION_PRESETS["B4_full"].apply_threshold is True
    assert ABLATION_PRESETS["B4_full"].use_abstain is False
    assert ABLATION_PRESETS["B5_plus_abstain"].use_abstain is True


def test_config_label_reflects_threshold():
    cfg = RetrievalConfig(min_score=0.85)
    assert "th=0.85" in cfg.label()


def test_eval_dataset_has_five_layers():
    cases = load_dataset(EVAL_SET)
    assert len(cases) == 60
    layers = {c.layer for c in cases}
    assert layers == {"fact", "paraphrase", "cross_doc", "abstain", "tail"}
    # abstain 10 条 + tail 里 3 条不可回答
    assert sum(1 for c in cases if c.should_abstain) == 13


def test_eval_cases_declare_school():
    cases = load_dataset(EVAL_SET)
    assert all(c.school == "EVAL" for c in cases)
