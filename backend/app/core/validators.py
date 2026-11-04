"""通用字段校验：目前集中处理中国大陆手机号。

统一规则：11 位、以 1 开头、第二位 3-9。
录入时容忍空格/短横线/全角数字（Excel 复制粘贴很常见），落库前一律规范化。
"""

from __future__ import annotations

import re
import unicodedata

MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")

_SEPARATORS = (" ", "-", "–", "—", ".", "(", ")", "\u3000")


def normalize_mobile(value: str | None) -> str:
    """去掉空格、短横线、括号，并把全角数字转成半角。"""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).strip()
    for sep in _SEPARATORS:
        text = text.replace(sep, "")
    return text


def is_mobile(value: str | None) -> bool:
    return bool(MOBILE_RE.match(normalize_mobile(value)))


def normalize_mobile_optional(value: str | None) -> str:
    """可选手机号：空串直接放过，非空则必须合法，返回规范化结果。"""
    if value is None:
        return ""
    normalized = normalize_mobile(value)
    if not normalized:
        return ""
    if not MOBILE_RE.match(normalized):
        raise ValueError("请填写 11 位手机号")
    return normalized
