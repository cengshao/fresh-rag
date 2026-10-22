"""生成 60 条分层评测集：backend/tests/rag_eval_v2.jsonl

分层：fact 30 / paraphrase 10 / cross_doc 5 / abstain 10 / tail 5。
所有题目针对 EVAL 评测语料库（10 所学校的报到指南汇总在同一个 KB 下），
因此检索必须在 10 份高度相似的文档里挑出正确的那一份。

用法：python datasets/tools/build_eval_set.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "datasets/schools/manifest.json").read_text(encoding="utf-8"))
OUT = ROOT / "backend/tests/rag_eval_v2.jsonl"

SCHOOLS = [(s["code"], s["name"]) for s in MANIFEST["schools"]]


def doc(name: str) -> str:
    return f"{name}新生报到指南（公开信息整理）"


def fact_cases() -> list[dict]:
    cases: list[dict] = []
    for _, name in SCHOOLS:
        cases.append({
            "school": "EVAL", "layer": "fact",
            "question": f"{name}报到需要携带哪些材料？",
            "expected_keywords": ["录取通知书"], "relevant_docs": [doc(name)],
        })
        cases.append({
            "school": "EVAL", "layer": "fact",
            "question": f"{name}报到的地点在哪里？",
            "expected_keywords": ["报到地点"], "relevant_docs": [doc(name)],
        })
        cases.append({
            "school": "EVAL", "layer": "fact",
            "question": f"{name}的学费怎么缴纳？",
            "expected_keywords": ["财务平台"], "relevant_docs": [doc(name)],
        })
    return cases


def paraphrase_cases() -> list[dict]:
    cases: list[dict] = []
    for _, name in SCHOOLS:
        cases.append({
            "school": "EVAL", "layer": "paraphrase",
            "question": f"去{name}办入学手续要带什么证件？",
            "expected_keywords": ["身份证"], "relevant_docs": [doc(name)],
        })
    return cases


def cross_doc_cases() -> list[dict]:
    pairs = [(SCHOOLS[0], SCHOOLS[1]), (SCHOOLS[2], SCHOOLS[3]),
             (SCHOOLS[4], SCHOOLS[5]), (SCHOOLS[6], SCHOOLS[7]), (SCHOOLS[8], SCHOOLS[9])]
    cases: list[dict] = []
    for (_, a), (_, b) in pairs:
        cases.append({
            "school": "EVAL", "layer": "cross_doc",
            "question": f"{a}和{b}的报到流程环节分别是什么？",
            "expected_keywords": [], "relevant_docs": [doc(a), doc(b)],
        })
    return cases


def abstain_cases() -> list[dict]:
    cases: list[dict] = []
    for _, name in SCHOOLS:
        cases.append({
            "school": "EVAL", "layer": "abstain", "should_abstain": True,
            "question": f"{name}的校长是谁？",
            "expected_keywords": [], "relevant_docs": [],
        })
    return cases


def tail_cases() -> list[dict]:
    return [
        {"school": "EVAL", "layer": "tail", "should_abstain": True,
         "question": "学校附近哪家火锅最好吃？", "relevant_docs": []},
        {"school": "EVAL", "layer": "tail", "should_abstain": True,
         "question": "今年录取分数线是多少？", "relevant_docs": []},
        {"school": "EVAL", "layer": "tail",
         "question": "家长开车送我能进学校吗", "expected_keywords": ["车辆"],
         "relevant_docs": [doc(SCHOOLS[0][1])]},
        {"school": "EVAL", "layer": "tail",
         "question": "宿舍能不能提前一天住", "expected_keywords": ["宿管"],
         "relevant_docs": [doc(SCHOOLS[1][1])]},
        {"school": "EVAL", "layer": "tail", "should_abstain": True,
         "question": "帮我订一张明天去学校的高铁票", "relevant_docs": []},
    ]


def main() -> None:
    cases = [*fact_cases(), *paraphrase_cases(), *cross_doc_cases(),
             *abstain_cases(), *tail_cases()]
    with OUT.open("w", encoding="utf-8") as fh:
        for case in cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")

    counts: dict[str, int] = {}
    for c in cases:
        counts[c["layer"]] = counts.get(c["layer"], 0) + 1
    print(f"已生成 {len(cases)} 条 → {OUT}")
    print("分层：", counts)


if __name__ == "__main__":
    main()
