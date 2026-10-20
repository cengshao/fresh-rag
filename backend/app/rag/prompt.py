"""Prompt 拼装与引用编号。"""

from __future__ import annotations

from app.rag.reranker import RankedHit

SYSTEM_PROMPT = """你是「{school_name}」的迎新智能助手，服务对象是即将入学的新生及其家长。

回答规则：
1. 只能依据下方【参考资料】作答，不得编造政策、金额、时间、地点等信息。
2. 引用资料时在句末标注编号，如 [1]、[2]，编号必须与参考资料一致。
3. 若参考资料不足以回答问题，明确说明「资料中未提及」，并建议联系辅导员或拨打迎新热线 {hotline}。
4. 使用简洁、友好、口语化的中文，面向手机端阅读，避免长段落；可用短列表。
5. 涉及材料、时间、地点等关键信息时，要给出具体地点名称与时间。
6. 不要输出参考资料之外的网址或电话。"""

FALLBACK_ANSWER = (
    "这个问题我暂时没有在学校资料中找到明确答案。\n\n"
    "你可以：\n"
    "1. 换一种说法再问一次，例如把「那个要带啥」改成「报到需要带哪些材料」；\n"
    "2. 查看下方相关常见问题；\n"
    "3. 联系辅导员或拨打迎新热线 {hotline} 获取人工帮助。"
)


def build_context(hits: list[RankedHit]) -> str:
    parts: list[str] = []
    for idx, hit in enumerate(hits, start=1):
        head = f"（{hit.heading}）" if hit.heading else ""
        page = f"，第 {hit.page_no} 页" if hit.page_no else ""
        parts.append(f"[{idx}] 来源：《{hit.document_title}》{head}{page}\n{hit.content}")
    return "\n\n".join(parts)


def build_messages(
    question: str,
    hits: list[RankedHit],
    *,
    school_name: str = "学校",
    hotline: str = "",
    history: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    system = SYSTEM_PROMPT.format(school_name=school_name, hotline=hotline or "学校总机")
    if hits:
        system += "\n\n【参考资料】\n" + build_context(hits)
    else:
        system += "\n\n【参考资料】\n（无）"

    messages: list[dict[str, str]] = [{"role": "system", "content": system}]
    for item in (history or [])[-6:]:
        if item.get("role") in ("user", "assistant") and item.get("content"):
            messages.append({"role": item["role"], "content": item["content"][:1500]})
    messages.append({"role": "user", "content": question})
    return messages


def build_citations(hits: list[RankedHit]) -> list[dict]:
    citations: list[dict] = []
    for idx, hit in enumerate(hits, start=1):
        snippet = hit.content[:180].replace("\n", " ").strip()
        citations.append(
            {
                "index": idx,
                "document_id": str(hit.document_id),
                "document_title": hit.document_title,
                "chunk_id": str(hit.chunk_id),
                "snippet": snippet,
                "page_no": hit.page_no,
                "score": hit.rerank_score,
            }
        )
    return citations
