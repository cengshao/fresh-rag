"""检索策略开关（消融实验用）。

默认值必须与改造前的行为完全一致，否则会悄悄改变线上问答质量。
消融实验通过显式传入不同配置跑同一数据集，而不是复制一份检索代码。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievalConfig:
    use_keyword: bool = True      # 关键词（近似 BM25）召回
    use_rerank: bool = True       # 三路加权重排
    apply_threshold: bool = True  # 低分兜底（阈值过滤）
    use_abstain: bool = True      # 可回答性判定（区分“相关”与“有答案”）
    top_k: int | None = None
    min_score: float | None = None  # 覆盖全局 SCORE_THRESHOLD，用于阈值敏感性实验

    def label(self) -> str:
        th = f"{self.min_score:.2f}" if self.min_score is not None else int(self.apply_threshold)
        return (
            f"kw={int(self.use_keyword)}"
            f"_rr={int(self.use_rerank)}"
            f"_th={th}"
            f"_ab={int(self.use_abstain)}"
        )


# 五组消融配置：基线 → 加关键词 → 加重排 → 加阈值 → 加可回答性判定
# B1–B4 关闭 use_abstain，保持历史消融口径不变；B5 才叠加 answerability
ABLATION_PRESETS: dict[str, RetrievalConfig] = {
    "B1_vector_only": RetrievalConfig(
        use_keyword=False, use_rerank=False, apply_threshold=False, use_abstain=False
    ),
    "B2_plus_keyword": RetrievalConfig(
        use_keyword=True, use_rerank=False, apply_threshold=False, use_abstain=False
    ),
    "B3_plus_rerank": RetrievalConfig(
        use_keyword=True, use_rerank=True, apply_threshold=False, use_abstain=False
    ),
    "B4_full": RetrievalConfig(
        use_keyword=True, use_rerank=True, apply_threshold=True, use_abstain=False
    ),
    "B5_plus_abstain": RetrievalConfig(
        use_keyword=True, use_rerank=True, apply_threshold=True, use_abstain=True
    ),
}

DEFAULT_CONFIG = RetrievalConfig()
