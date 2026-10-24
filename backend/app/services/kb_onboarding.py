"""高校知识库接入：清点、清洗、去重、清单校验与导入。

设计约束：

- 原始目录只读，本模块只读取源文件；
- 正文以 Markdown 为准，HTML/JPG 只作为来源证据；
- 清洗后的正文和 manifest 进入独立目录，便于评审与版本对比；
- 图片型文章不做“空正文入库”，标记为 ``ocr_required``；
- 导入按 ``document_key + version`` 管理，新版本索引成功后才切换启停。
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

CONTROLLED_CATEGORIES = (
    "报到须知",
    "报到流程",
    "交通接站",
    "宿舍生活",
    "缴费资助",
    "材料档案",
    "校园服务",
    "安全防诈",
    "学习教务",
    "联系方式",
    "其他",
)

SCHOOLS: dict[str, dict[str, str]] = {
    "HQU": {"name": "华侨大学", "city": "泉州/厦门", "province": "福建"},
    "XMU": {"name": "厦门大学", "city": "厦门", "province": "福建"},
    "QZTC": {"name": "泉州师范学院", "city": "泉州", "province": "福建"},
    "FZU": {"name": "福州大学", "city": "福州", "province": "福建"},
    "FAFU": {"name": "福建农林大学", "city": "福州", "province": "福建"},
    "FJUT": {"name": "福建理工大学", "city": "福州", "province": "福建"},
    "JMU": {"name": "集美大学", "city": "厦门", "province": "福建"},
}

SCHOOL_BY_DIR = {meta["name"]: code for code, meta in SCHOOLS.items()}

_ASSET_ROLES = {
    ".md": "adopted_content",
    ".markdown": "adopted_content",
    ".html": "source_evidence",
    ".htm": "source_evidence",
    ".jpg": "visual_evidence",
    ".jpeg": "visual_evidence",
    ".png": "visual_evidence",
    ".txt": "source_index",
}

_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_DATE_RE = re.compile(r"_?\s*(\d{4})年(\d{1,2})月(\d{1,2})日[^_\n]*_?")
_HEADING_NUMBER_RE = re.compile(r"^(?:第?[0-9一二三四五六七八九十]{1,2}[章节部分]?\s*[｜|.、]\s*|\d{1,2}[.、]\s*)")
_SUB_HEADING_RE = re.compile(r"^[（(][一二三四五六七八九十]+[）)]")
_BOLD_ONLY_RE = re.compile(r"^\*\*\s*(.*?)\s*\*\*$")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_MULTI_SPACE_RE = re.compile(r"[ \t\u3000]{2,}")
_DOCUMENT_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,80}$")

_NOISE_LINES = {
    "在小说阅读器读本章",
    "去阅读",
    "继续滑动看下一个",
    "向上滑动看下一个",
    "轻触阅读原文",
    "预览时标签不可点",
    "微信扫一扫",
    "使用小程序",
    "关注该公众号",
    "取消  允许",
    "取消",
    "允许",
    "分析",
    "视频",
    "小程序",
    "赞",
    "在看",
    "分享",
    "留言",
    "收藏",
    "听过",
    "不喜欢",
    "知道了",
    "使用完整服务",
    "轻点两下取消赞",
    "轻点两下取消在看",
}
_NOISE_PREFIXES = (
    "，轻点两下取消",
    "微信扫一扫可打开此内容",
)
_TAIL_MARKERS = (
    "预览时标签不可点",
    "微信扫一扫",
    "使用完整服务",
    "近期热门文章",
    "点个「",
)
_TAIL_LINE_RE = re.compile(
    r"(?:本期\s*编辑|责任编辑|编辑|责编|审核|排版|校对|资料来源)\s*[:：]"
)


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def normalize_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw)
    return _ZERO_WIDTH_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def _clean_title(value: str) -> str:
    title = _IMAGE_RE.sub("", _LINK_RE.sub(r"\1", value or ""))
    title = _HTML_TAG_RE.sub("", title).replace("**", "").strip(" \t#*_")
    return re.sub(r"\s+", " ", title).strip().lstrip("@").strip()


def extract_h1(raw: str) -> str:
    for line in normalize_text(raw).splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return _clean_title(match.group(1))
    return ""


def extract_published_date(raw: str) -> tuple[str, str]:
    """返回 (ISO 日期, 原文日期行)。"""
    for line in normalize_text(raw).splitlines()[:40]:
        match = _DATE_RE.search(line)
        if match:
            try:
                parsed = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                continue
            return parsed.isoformat(), line.strip()
    return "", ""


def extract_source_urls(log_paths: Iterable[Path]) -> dict[str, dict[str, str]]:
    """从下载日志恢复文章标题、原始 URL、抓取时间和日志文件。"""
    mapping: dict[str, dict[str, str]] = {}
    for log_path in sorted(log_paths):
        current = ""
        collected_at = ""
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            stamp = re.match(r"^\[([^\]]+)\]", line)
            if stamp:
                collected_at = stamp.group(1)
            start = re.search(r"开始下载.*?链接：(\S+)", line)
            if start:
                current = start.group(1)
                continue
            cover = re.search(r"下载封面\s+(.*?)，链接：", line)
            if cover and current:
                title = _clean_title(cover.group(1))
                mapping[title] = {
                    "url": current,
                    "collected_at": collected_at,
                    "log_file": log_path.name,
                }
                current = ""
    return mapping


def _heading_level(text: str) -> int:
    if re.match(r"^\d{1,2}\s*[｜|]", text):
        return 2
    if _SUB_HEADING_RE.match(text):
        return 3
    if _HEADING_NUMBER_RE.match(text):
        return 3
    return 3


def _normalize_heading(text: str) -> str:
    heading = text.strip(" \t*_")
    heading = re.sub(r"^\d{1,2}\s*[｜|]\s*", "", heading)
    heading = re.sub(r"^\d{1,2}[.、]\s*", "", heading)
    return heading.strip(" ：:，,。.;；")


def clean_markdown(
    raw: str,
    *,
    title: str,
    school_name: str,
    source_url: str,
    published_at: str,
) -> str:
    """把公众号 Markdown 清洗成可索引的公开信息整理稿。

    只删除排版噪声、图片和界面文案；正文事实、数字、电话、日期原样保留。
    """
    text = _IMAGE_RE.sub("", normalize_text(raw))
    # 公众号编辑器会生成跨行的空链接，先整体处理，再按行清洗。
    text = re.sub(r"\[\s*\]\([^)]*\)", "", text, flags=re.DOTALL)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text, flags=re.DOTALL)
    lines = text.splitlines()

    h1_index = next((i for i, line in enumerate(lines) if re.match(r"^#\s+", line)), -1)
    date_index = next(
        (i for i, line in enumerate(lines[:40]) if _DATE_RE.search(line)),
        -1,
    )
    if h1_index >= 0 and date_index > h1_index:
        lines = lines[: h1_index + 1] + lines[date_index + 1 :]

    # 页面尾部通常是公众号操作区、编辑署名或推荐阅读，只从后半段截断，
    # 避免误伤正文中偶然出现的同名词。
    cutoff = len(lines)
    for marker in _TAIL_MARKERS:
        positions = [i for i, line in enumerate(lines) if marker in line and i > len(lines) // 2]
        if positions:
            cutoff = min(cutoff, min(positions))
    for index, line in enumerate(lines):
        if index > len(lines) // 2 and _TAIL_LINE_RE.search(line):
            cutoff = min(cutoff, index)
            break
    lines = lines[:cutoff]

    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned.append("")
            continue
        if stripped in _NOISE_LINES or stripped.startswith(_NOISE_PREFIXES):
            continue
        if re.fullmatch(r"[_*\-—–·\s]+", stripped):
            continue
        if stripped.startswith("![") and stripped.endswith(")"):
            continue
        # 多行链接在清洗后可能只剩闭合片段，直接丢弃。
        if re.match(r"^\]\(https?://[^)]+\)$", stripped):
            continue

        stripped = _IMAGE_RE.sub("", stripped)
        stripped = _LINK_RE.sub(r"\1", stripped)
        stripped = _HTML_TAG_RE.sub("", stripped)
        stripped = (
            stripped.replace("&nbsp;", " ")
            .replace("&amp;", "&")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
        )
        stripped = _MULTI_SPACE_RE.sub(" ", stripped).strip()
        if not stripped:
            continue

        bold = _BOLD_ONLY_RE.fullmatch(stripped)
        if bold:
            body = bold.group(1).strip(" ：:，,。.;；")
            if body and len(body) <= 40 and not re.search(r"[。！？!?]$", body):
                cleaned.append(f"{'#' * _heading_level(body)} {_normalize_heading(body)}")
                continue

        stripped = stripped.replace("**", "").strip()
        cleaned.append(stripped)

    body = _MULTI_BLANK_RE.sub("\n\n", "\n".join(cleaned)).strip()
    if not title:
        title = extract_h1(raw) or "未命名文档"
    published = published_at or "发布日期未标注"
    header = (
        f"# {title}\n\n"
        f"> 来源：{school_name}官方公开信息｜发布日期：{published}\n"
        f"> 原文链接：{source_url or '未标注'}\n"
        f"> 资料类型：公开信息整理稿。若与学校最新通知不一致，以学校官方发布为准。\n"
    )
    # 去掉原 H1，避免重复。
    body = re.sub(r"^#\s+[^\n]*\n?", "", body, count=1).lstrip()
    return _MULTI_BLANK_RE.sub("\n\n", f"{header}\n{body}\n").strip() + "\n"


def content_checksum(content: str) -> str:
    canonical = re.sub(r"\s+", "", normalize_text(content)).lower()
    return sha256_bytes(canonical.encode("utf-8"))


def count_source_images(raw: str) -> int:
    return len(_IMAGE_RE.findall(normalize_text(raw)))


def assess_extractability(raw: str, cleaned: str) -> dict[str, Any]:
    images = count_source_images(raw)
    body_chars = len(re.sub(r"^>.*$", "", cleaned, flags=re.MULTILINE).strip())
    image_density = body_chars / max(images, 1)
    # 只有“文字几乎为空、信息主要在图片”的文章才阻断；有大量正文但含图表的手册
    # 仍可入库，同时标记覆盖风险，后续做选择性 OCR 补充。
    needs_ocr = images >= 20 and (body_chars < 800 or image_density < 20)
    ocr_recommended = images >= 15 and image_density < 150
    return {
        "source_image_count": images,
        "body_chars": body_chars,
        "chars_per_image": round(image_density, 1),
        "ocr_required": needs_ocr,
        "ocr_recommended": ocr_recommended,
        "reason": (
            f"正文仅 {body_chars} 字、含 {images} 张图片，主要信息在图片中"
            if needs_ocr
            else (
                f"正文 {body_chars} 字、含 {images} 张图片，部分图表信息可能未覆盖，建议选择性 OCR"
                if ocr_recommended
                else ""
            )
        ),
    }


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def scan_inventory(source_root: Path) -> list[dict[str, Any]]:
    """逐文件生成清单；哈希用于跨格式/跨目录精确去重。"""
    rows: list[dict[str, Any]] = []
    if not source_root.exists():
        raise FileNotFoundError(f"源目录不存在：{source_root}")

    for path in sorted(p for p in source_root.rglob("*") if p.is_file()):
        relative = _relative(path, source_root)
        top = relative.split("/", 1)[0] if "/" in relative else ""
        school_name = top if top in SCHOOL_BY_DIR else ""
        suffix = path.suffix.lower()
        rows.append(
            {
                "school_code": SCHOOL_BY_DIR.get(school_name, ""),
                "school_name": school_name,
                "relative_path": relative,
                "file_name": path.name,
                "extension": suffix,
                "size_bytes": path.stat().st_size,
                "modified_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(
                    timespec="seconds"
                ),
                "sha256": sha256_file(path),
                "asset_role": _ASSET_ROLES.get(suffix, "other"),
                "duplicate_group": "",
                "disposition": "pending_review",
                "notes": "",
            }
        )

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["sha256"]].append(row)
    for index, (_digest, items) in enumerate(
        sorted((k, v) for k, v in groups.items() if len(v) > 1), start=1
    ):
        group = f"D{index:03d}"
        for item in items:
            item["duplicate_group"] = group
            item["disposition"] = "duplicate_evidence"
            item["notes"] = f"与 {len(items) - 1} 个文件内容完全相同"

    for row in rows:
        if row["disposition"] == "duplicate_evidence":
            continue
        if row["asset_role"] == "adopted_content":
            row["disposition"] = "clean_and_review"
        elif row["asset_role"] in ("source_evidence", "visual_evidence"):
            row["disposition"] = "keep_as_evidence"
        elif row["asset_role"] == "source_index":
            row["disposition"] = "keep_for_provenance"
        else:
            row["disposition"] = "exclude_unsupported"
    return rows


def write_inventory_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "school_code",
        "school_name",
        "relative_path",
        "file_name",
        "extension",
        "size_bytes",
        "modified_at",
        "sha256",
        "asset_role",
        "duplicate_group",
        "disposition",
        "notes",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        import csv

        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def inventory_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_school: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = row["school_name"] or "根目录"
        bucket = by_school.setdefault(
            name,
            {"files": 0, "size_bytes": 0, "extensions": Counter()},
        )
        bucket["files"] += 1
        bucket["size_bytes"] += row["size_bytes"]
        bucket["extensions"][row["extension"] or "(none)"] += 1
    duplicate_groups = {row["duplicate_group"] for row in rows if row["duplicate_group"]}
    return {
        "total_files": len(rows),
        "total_bytes": sum(row["size_bytes"] for row in rows),
        "duplicate_groups": len(duplicate_groups),
        "duplicate_files": sum(1 for row in rows if row["duplicate_group"]),
        "schools": {
            name: {
                "files": value["files"],
                "size_bytes": value["size_bytes"],
                "extensions": dict(sorted(value["extensions"].items())),
            }
            for name, value in sorted(by_school.items())
        },
    }


def find_source_url(raw: str, source_urls: dict[str, dict[str, str]], fallback_stem: str) -> dict[str, str]:
    h1 = extract_h1(raw)
    candidates = [fallback_stem, h1]
    for candidate in candidates:
        if candidate in source_urls:
            return source_urls[candidate]
    normalized = {_clean_title(key): value for key, value in source_urls.items()}
    for candidate in candidates:
        if _clean_title(candidate) in normalized:
            return normalized[_clean_title(candidate)]
    return {"url": "", "collected_at": "", "log_file": ""}


def near_duplicate_pairs(documents: list[dict[str, Any]], threshold: float = 0.72) -> list[dict[str, Any]]:
    """只在同校候选内比较字符 4-gram，避免全量两两比较。"""
    grouped: dict[str, list[tuple[dict[str, Any], set[str]]]] = defaultdict(list)
    for doc in documents:
        content = Path(doc["_absolute_file"]).read_text(encoding="utf-8")
        body = re.sub(r"^>.*$", "", content, flags=re.MULTILINE)
        compact = re.sub(r"\s+", "", body)
        grams = {compact[i : i + 4] for i in range(max(0, len(compact) - 3))}
        grouped[doc["school_code"]].append((doc, grams))

    pairs: list[dict[str, Any]] = []
    for school_code, items in grouped.items():
        for i, (left, left_grams) in enumerate(items):
            for right, right_grams in items[i + 1 :]:
                if not left_grams or not right_grams:
                    continue
                similarity = len(left_grams & right_grams) / len(left_grams | right_grams)
                if similarity >= threshold:
                    pairs.append(
                        {
                            "school_code": school_code,
                            "left": left["document_key"],
                            "right": right["document_key"],
                            "similarity": round(similarity, 4),
                            "decision": "manual_review",
                        }
                    )
    return sorted(pairs, key=lambda item: (-item["similarity"], item["left"], item["right"]))


def validate_manifest(
    manifest: dict[str, Any],
    *,
    base_dir: Path,
    source_root: Path | None = None,
) -> list[str]:
    issues: list[str] = []
    docs = manifest.get("documents") or []
    if not isinstance(docs, list):
        return ["documents 必须是数组"]
    if not docs:
        issues.append("manifest 没有可导入文档")

    required = (
        "document_key",
        "school_code",
        "school_name",
        "title",
        "category",
        "language",
        "academic_year",
        "source_file",
        "source_url",
        "source_checksum",
        "content_checksum",
        "normalized_checksum",
        "file",
        "version",
        "effective_from",
        "effective_to",
        "tags",
        "review_status",
    )
    seen_keys: set[str] = set()
    seen_hashes: set[tuple[str, str]] = set()
    root = source_root or Path(manifest.get("source_root", ""))
    for index, doc in enumerate(docs, start=1):
        label = doc.get("document_key") or f"#{index}"
        missing = [key for key in required if doc.get(key) in (None, "", [])]
        if missing:
            issues.append(f"{label}: 缺少必填字段 {', '.join(missing)}")
            continue
        if not _DOCUMENT_KEY_RE.fullmatch(doc["document_key"]):
            issues.append(f"{label}: document_key 只能使用小写字母、数字和短横线")
        if doc["school_code"] not in SCHOOLS:
            issues.append(f"{label}: 未登记学校代码 {doc['school_code']}")
        if doc["school_name"] != SCHOOLS.get(doc["school_code"], {}).get("name"):
            issues.append(f"{label}: 学校名称与代码不一致")
        if doc["category"] not in CONTROLLED_CATEGORIES:
            issues.append(f"{label}: 分类不在受控词表 {doc['category']}")
        if not isinstance(doc["tags"], list) or not all(
            isinstance(tag, str) and tag.strip() for tag in doc["tags"]
        ):
            issues.append(f"{label}: tags 必须是非空字符串数组")
        if not validate_source_url(str(doc["source_url"])):
            issues.append(f"{label}: source_url 必须是有效的 https 原始链接")
        try:
            start = date.fromisoformat(str(doc["effective_from"]))
            end = date.fromisoformat(str(doc["effective_to"]))
            if end < start:
                issues.append(f"{label}: effective_to 早于 effective_from")
        except ValueError:
            issues.append(f"{label}: 有效期不是 ISO 日期")
        if doc["document_key"] in seen_keys:
            issues.append(f"{label}: document_key 重复")
        seen_keys.add(doc["document_key"])
        hash_key = (doc["school_code"], doc["normalized_checksum"])
        if hash_key in seen_hashes:
            issues.append(f"{label}: 同校规范化正文哈希重复")
        seen_hashes.add(hash_key)

        doc_path = base_dir / doc["file"]
        if not _is_within(doc_path, base_dir):
            issues.append(f"{label}: 规范稿路径越出接入目录")
        elif not doc_path.exists():
            issues.append(f"{label}: 规范稿不存在 {doc['file']}")
        else:
            content = doc_path.read_text(encoding="utf-8")
            if sha256_file(doc_path) != doc["content_checksum"]:
                issues.append(f"{label}: 规范稿字节哈希与 manifest 不一致")
            if content_checksum(content) != doc["normalized_checksum"]:
                issues.append(f"{label}: 规范稿规范化哈希与 manifest 不一致")
            if len(content) < 300:
                issues.append(f"{label}: 规范稿不足 300 字")
            if _IMAGE_RE.search(content):
                issues.append(f"{label}: 规范稿仍含图片引用")
            standalone = {line.strip() for line in content.splitlines()}
            noise = sorted(standalone & _NOISE_LINES)
            if noise:
                issues.append(f"{label}: 规范稿仍含界面噪声 {noise}")
            if not content.startswith("# "):
                issues.append(f"{label}: 规范稿缺少 H1")
            if doc["school_name"] not in content.splitlines()[0]:
                issues.append(f"{label}: 规范稿标题未包含学校名")

        if root:
            source_path = root / doc["source_file"]
            if not _is_within(source_path, root):
                issues.append(f"{label}: 源文件路径越出源目录")
            elif not source_path.exists():
                issues.append(f"{label}: 源文件不存在 {doc['source_file']}")
            elif sha256_file(source_path) != doc["source_checksum"]:
                issues.append(f"{label}: 源文件哈希已变化，需重建")

        release = doc.get("release") or {}
        review = doc.get("review") or {}
        if doc.get("publish_approved") and not release.get("staging_approved"):
            issues.append(f"{label}: publish_approved 与 release.staging_approved 冲突")
        if review.get("production_approved") and not review.get("school_reviewed"):
            issues.append(f"{label}: 未经学校审核却批准生产发布")

    excluded = manifest.get("excluded") or []
    for item in excluded:
        if not item.get("reason"):
            issues.append(f"排除项 {item.get('source_file', '?')}: 缺少原因")
    return issues


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_manifest(
    *,
    source_root: Path,
    catalog: dict[str, Any],
    manifest_path: Path,
) -> dict[str, Any]:
    log_paths = sorted(source_root.glob("log*.txt"))
    source_urls = extract_source_urls(log_paths)
    base_dir = manifest_path.parent
    documents: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    for entry in catalog.get("documents", []):
        relative = entry["source_file"]
        source_path = source_root / relative
        if not source_path.exists():
            raise FileNotFoundError(f"catalog 源文件不存在：{source_path}")
        raw = source_path.read_text(encoding="utf-8")
        stem = source_path.stem
        source = find_source_url(raw, source_urls, stem)
        published_at, published_line = extract_published_date(raw)
        if not source.get("url"):
            raise ValueError(f"无法从日志恢复来源 URL：{relative}")
        if not published_at:
            raise ValueError(f"无法识别发布日期：{relative}")

        school_code = entry["school_code"]
        school_name = SCHOOLS[school_code]["name"]
        source_title = extract_h1(raw)
        title = f"{school_name}｜{_clean_title(source_title)}"
        cleaned = clean_markdown(
            raw,
            title=title,
            school_name=school_name,
            source_url=source["url"],
            published_at=published_at,
        )
        quality = assess_extractability(raw, cleaned)
        document_key = entry["document_key"]

        if entry.get("ocr_required") or quality["ocr_required"]:
            excluded.append(
                {
                    "document_key": document_key,
                    "school_code": school_code,
                    "school_name": school_name,
                    "source_file": relative,
                    "source_url": source["url"],
                    "published_at": published_at,
                    "status": "blocked",
                    "reason": entry.get("exclude_reason")
                    or quality["reason"]
                    or "图片型正文需要 OCR 后人工校对",
                    "quality": quality,
                }
            )
            continue

        target = Path("documents") / school_code.lower() / f"{document_key}.md"
        target_path = base_dir / target
        target_path.parent.mkdir(parents=True, exist_ok=True)
        blob = cleaned.encode("utf-8")
        target_path.write_bytes(blob)
        documents.append(
            {
                "document_key": document_key,
                "school_code": school_code,
                "school_name": school_name,
                "title": title,
                "category": entry["category"],
                "tags": entry.get("tags", []),
                "language": "zh-CN",
                "academic_year": entry.get("academic_year", "2026-2027"),
                "campus_scope": entry.get("campus_scope", "all"),
                "campus_name": entry.get("campus_name", "主校区"),
                "source_file": relative,
                "source_name": f"{school_name}官方公开信息",
                "source_url": source["url"],
                "source_published_at": published_at,
                "source_published_line": published_line,
                "source_collected_at": source.get("collected_at", ""),
                "source_log": source.get("log_file", ""),
                "source_checksum": sha256_file(source_path),
                "content_checksum": sha256_bytes(blob),
                "normalized_checksum": content_checksum(cleaned),
                "file": target.as_posix(),
                "file_size": len(blob),
                "char_count": len(cleaned),
                "version": 1,
                "supersedes": "",
                "effective_from": entry["effective_from"],
                "effective_to": entry["effective_to"],
                "review_status": entry.get("review_status", "engineering_reviewed"),
                "review": {
                    "engineer": entry.get("reviewer", "知识库工程组"),
                    "reviewed_at": utc_now(),
                    "school_reviewed": bool(entry.get("school_reviewed", False)),
                    "school_reviewer": entry.get("school_reviewer", ""),
                    "production_approved": bool(entry.get("production_approved", False)),
                },
                "release": {
                    "staging_approved": bool(entry.get("staging_approved", True)),
                    "production_approved": bool(entry.get("production_approved", False)),
                },
                "publish_approved": bool(entry.get("staging_approved", True)),
                "visibility": "school",
                "usage_note": "依据学校官方公众号公开信息整理，保留原文链接；未获书面转载授权，仅用于校内迎新问答。",
                "quality": quality,
                "duplicate_review": "none",
            }
        )

    manifest = {
        "schema_version": 1,
        "catalog_version": catalog.get("catalog_version", 1),
        "generated_at": utc_now(),
        "source_root": source_root.resolve().as_posix(),
        "defaults": {
            "language": "zh-CN",
            "visibility": "school",
            "version_policy": "document_key+version，新版本索引成功后再切换启停",
        },
        "retire_after_import": catalog.get("retire_after_import", []),
        "documents": documents,
        "excluded": excluded,
    }
    manifest["duplicate_candidates"] = near_duplicate_pairs(
        [dict(doc, _absolute_file=str(base_dir / doc["file"])) for doc in documents]
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _doc_query_text(manifest: dict[str, Any]) -> str:
    lines = [
        "# 高校知识库接入去重报告",
        "",
        f"- 生成时间：{manifest['generated_at']}",
        f"- 可入库文档：{len(manifest['documents'])}",
        f"- 阻断项：{len(manifest.get('excluded', []))}",
        f"- 近似重复候选：{len(manifest.get('duplicate_candidates', []))}",
        "",
        "## 处理规则",
        "",
        "- 文件 SHA256 相同：视为完全重复，仅保留一个来源记录。",
        "- 同名 HTML/Markdown：Markdown 作为清洗底稿，HTML 作为来源证据，不重复入库。",
        "- 同校正文哈希相同：不重复建文档。",
        "- 近似重复：只生成候选，必须人工判定为新版、互补或重复，禁止自动删除。",
        "",
        "## 近似重复候选",
        "",
    ]
    candidates = manifest.get("duplicate_candidates") or []
    if not candidates:
        lines.append("无。")
    else:
        for item in candidates:
            lines.append(
                f"- `{item['school_code']}`：`{item['left']}` ↔ `{item['right']}`，"
                f"相似度 {item['similarity']:.2%}，结论：待人工复核"
            )
    lines.extend(["", "## 阻断项", ""])
    excluded = manifest.get("excluded") or []
    if not excluded:
        lines.append("无。")
    else:
        for item in excluded:
            lines.append(
                f"- `{item['document_key']}`（{item['school_name']}）：{item['reason']}；"
                f"来源 {item['source_url']}"
            )
    return "\n".join(lines) + "\n"


def write_duplicate_report(manifest: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_doc_query_text(manifest), encoding="utf-8")


def manifest_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    docs = manifest.get("documents", [])
    return {
        "documents": len(docs),
        "excluded": len(manifest.get("excluded", [])),
        "schools": dict(Counter(doc["school_code"] for doc in docs)),
        "characters": sum(doc.get("char_count", 0) for doc in docs),
        "duplicate_candidates": len(manifest.get("duplicate_candidates", [])),
        "staging_approved": sum(1 for doc in docs if doc.get("publish_approved")),
        "production_approved": sum(
            1 for doc in docs if (doc.get("review") or {}).get("production_approved")
        ),
    }


async def import_manifest_documents(
    db: Any,
    *,
    manifest: dict[str, Any],
    base_dir: Path,
    upload_root: Path,
    school_code: str,
    target: str,
    publish: bool,
    operator: Any | None = None,
    only_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    """把 manifest 中的指定学校文档导入数据库并建立索引。

    先以禁用状态建新版本，索引成功后再切换旧版本；失败时旧版本保持可用。
    """
    from sqlalchemy import select

    from app.models import Campus, KbDocument, School
    from app.rag.indexer import index_document
    from app.services.audit import log_action

    if target not in ("staging", "production"):
        raise ValueError("target 只能是 staging 或 production")
    if publish and target == "production":
        unapproved = [
            doc["document_key"]
            for doc in manifest.get("documents", [])
            if doc["school_code"] == school_code
            and not (doc.get("release") or {}).get("production_approved")
        ]
        if unapproved:
            raise PermissionError(
                "生产发布被审核门禁阻止：" + ", ".join(sorted(unapproved))
            )

    school = (
        await db.execute(select(School).where(School.code == school_code))
    ).scalar_one_or_none()
    if school is None:
        return [
            {
                "school_code": school_code,
                "status": "blocked",
                "reason": "目标学校未建立，需平台超管完成建校与校区配置",
            }
        ]
    campus = (
        await db.execute(
            select(Campus)
            .where(Campus.school_id == school.id)
            .order_by(Campus.is_main.desc(), Campus.sort_order, Campus.name)
        )
    ).scalars().first()
    if campus is None:
        return [
            {
                "school_code": school_code,
                "status": "blocked",
                "reason": "目标学校没有可用校区",
            }
        ]

    results: list[dict[str, Any]] = []
    docs = [
        doc
        for doc in manifest.get("documents", [])
        if doc["school_code"] == school_code
        and (not only_keys or doc["document_key"] in only_keys)
    ]
    docs.sort(key=lambda doc: (doc["category"], doc["document_key"]))

    for doc in docs:
        key = doc["document_key"]
        if not _DOCUMENT_KEY_RE.fullmatch(key):
            results.append(
                {
                    "document_key": key,
                    "school_code": school_code,
                    "status": "failed",
                    "reason": "document_key 含非法字符",
                }
            )
            continue
        if publish and not (doc.get("release") or {}).get(f"{target}_approved"):
            results.append(
                {
                    "document_key": key,
                    "school_code": school_code,
                    "status": "blocked",
                    "reason": f"缺少 {target}_approved 审核标记",
                }
            )
            continue
        content_path = base_dir / doc["file"]
        if not _is_within(content_path, base_dir):
            results.append(
                {
                    "document_key": key,
                    "school_code": school_code,
                    "status": "failed",
                    "reason": "规范稿路径越出接入目录",
                }
            )
            continue
        if not content_path.exists():
            results.append(
                {
                    "document_key": key,
                    "school_code": school_code,
                    "status": "failed",
                    "reason": f"规范稿不存在：{doc['file']}",
                }
            )
            continue
        blob = content_path.read_bytes()
        digest = sha256_bytes(blob)
        if digest != doc["content_checksum"]:
            results.append(
                {
                    "document_key": key,
                    "school_code": school_code,
                    "status": "failed",
                    "reason": "规范稿哈希与 manifest 不一致，请重新构建",
                }
            )
            continue

        existing_rows = (
            await db.execute(
                select(KbDocument)
                .where(
                    KbDocument.school_id == school.id,
                    KbDocument.title == doc["title"],
                )
                .order_by(KbDocument.version.desc())
            )
        ).scalars().all()
        current = existing_rows[0] if existing_rows else None
        if current is not None and current.checksum == digest and current.status == "ready":
            if publish and not current.is_enabled:
                current.is_enabled = True
                for old in existing_rows[1:]:
                    old.is_enabled = False
                await log_action(
                    db,
                    action="publish",
                    module="knowledge_onboarding",
                    target=doc["title"],
                    detail={"document_key": key, "version": current.version, "target": target},
                    user=operator,
                    school_id=school.id,
                )
                await db.commit()
            results.append(
                {
                    "document_key": key,
                    "document_id": str(current.id),
                    "version": current.version,
                    "status": "skipped",
                    "reason": "内容未变化",
                }
            )
            continue

        duplicate = (
            await db.execute(
                select(KbDocument).where(
                    KbDocument.school_id == school.id,
                    KbDocument.checksum == digest,
                )
            )
        ).scalars().first()
        if duplicate is not None:
            results.append(
                {
                    "document_key": key,
                    "document_id": str(duplicate.id),
                    "version": duplicate.version,
                    "status": "skipped",
                    "reason": f"同校已有相同正文：{duplicate.title}",
                }
            )
            continue

        version = max((row.version or 1 for row in existing_rows), default=0) + 1
        doc_id = uuid.uuid4()
        target_dir = upload_root / "kb" / "onboarding" / school_code.lower() / key / f"v{version}"
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / "document.md"
        target_file.write_bytes(blob)

        row = KbDocument(
            id=doc_id,
            school_id=school.id,
            campus_id=campus.id,
            title=doc["title"][:200],
            category=doc["category"],
            file_name=target_file.name,
            file_path=str(target_file),
            file_type="md",
            file_size=len(blob),
            checksum=digest,
            status="pending",
            version=version,
            is_enabled=False,
            source_url=doc["source_url"],
            uploaded_by=operator.id if operator else None,
        )
        db.add(row)
        await log_action(
            db,
            action="import",
            module="knowledge_onboarding",
            target=doc["title"],
            detail={
                "document_key": key,
                "version": version,
                "category": doc["category"],
                "source_url": doc["source_url"],
                "target": target,
                "publish_requested": publish,
            },
            user=operator,
            school_id=school.id,
        )
        await db.commit()

        indexed = await index_document(doc_id, force=True)
        refreshed = (
            await db.execute(select(KbDocument).where(KbDocument.id == doc_id))
        ).scalar_one()
        # 索引器使用独立会话提交状态，当前会话的 identity map 可能仍是 pending。
        await db.refresh(refreshed)
        if indexed.get("status") != "ready" or refreshed.status != "ready":
            results.append(
                {
                    "document_key": key,
                    "document_id": str(doc_id),
                    "version": version,
                    "status": "failed",
                    "reason": refreshed.error_message or indexed.get("error") or "索引失败",
                }
            )
            continue

        if publish:
            for old in existing_rows:
                old.is_enabled = False
                old.status = "disabled"
            refreshed.is_enabled = True
            refreshed.status = "ready"
            await log_action(
                db,
                action="publish",
                module="knowledge_onboarding",
                target=doc["title"],
                detail={
                    "document_key": key,
                    "version": version,
                    "target": target,
                    "superseded_versions": [old.version for old in existing_rows],
                },
                user=operator,
                school_id=school.id,
            )
            await db.commit()

        results.append(
            {
                "document_key": key,
                "document_id": str(doc_id),
                "version": version,
                "chunks": indexed.get("chunks", refreshed.chunk_count),
                "characters": indexed.get("chars", refreshed.char_count),
                "status": "created",
                "enabled": refreshed.is_enabled,
                "reason": "",
            }
        )

    school_results = [row for row in results if row.get("school_code", school_code) == school_code]
    if publish and school_results and all(
        row.get("status") in ("created", "skipped") for row in school_results
    ):
        for item in manifest.get("retire_after_import", []):
            if item.get("school_code") != school_code:
                continue
            legacy_rows = (
                await db.execute(
                    select(KbDocument).where(
                        KbDocument.school_id == school.id,
                        KbDocument.title == item["title"],
                        KbDocument.is_enabled.is_(True),
                    )
                )
            ).scalars().all()
            for legacy in legacy_rows:
                legacy.is_enabled = False
                legacy.status = "disabled"
            if legacy_rows:
                await log_action(
                    db,
                    action="retire",
                    module="knowledge_onboarding",
                    target=item["title"],
                    detail={
                        "reason": item.get("reason", ""),
                        "document_ids": [str(row.id) for row in legacy_rows],
                        "replacement": [doc["document_key"] for doc in docs],
                    },
                    user=operator,
                    school_id=school.id,
                )
                await db.commit()
                results.append(
                    {
                        "document_key": f"legacy:{item['title']}",
                        "school_code": school_code,
                        "status": "retired",
                        "enabled": False,
                        "reason": item.get("reason", ""),
                    }
                )
    for entry in results:
        entry.setdefault("school_code", school_code)
    return results


_ID_CARD_RE = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_PHONE_RE = re.compile(r"(?:0\d{2,3}[-— ]?\d{7,8}|400[- ]?\d{3}[- ]?\d{4})")
_MONEY_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:元|万元|元/次|元/年)")
_DATE_FACT_RE = re.compile(r"(?:\d{4}年)?\d{1,2}月\d{1,2}日|\d{1,2}:\d{2}")


def review_content(manifest: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    """工程侧内容体检，不替代学校对高风险事实的最终确认。"""
    rows: list[dict[str, Any]] = []
    all_sensitive: list[dict[str, str]] = []
    for doc in manifest.get("documents", []):
        content = (base_dir / doc["file"]).read_text(encoding="utf-8")
        ids = sorted(set(_ID_CARD_RE.findall(content)))
        mobiles = []
        for match in _MOBILE_RE.finditer(content):
            line_start = content.rfind("\n", 0, match.start()) + 1
            line_end = content.find("\n", match.end())
            line = content[line_start : line_end if line_end >= 0 else len(content)]
            if not any(word in line for word in ("值班", "咨询", "热线", "电话", "联系")):
                mobiles.append(match.group(0))
        sensitive = [{"type": "id_card", "value": value} for value in ids]
        sensitive.extend({"type": "mobile", "value": value} for value in set(mobiles))
        for item in sensitive:
            all_sensitive.append({**item, "document_key": doc["document_key"]})
        review = doc.get("review") or {}
        complete = all(
            doc.get(field)
            for field in (
                "title",
                "category",
                "tags",
                "academic_year",
                "source_url",
                "source_published_at",
                "effective_from",
                "effective_to",
                "content_checksum",
                "normalized_checksum",
            )
        )
        rows.append(
            {
                "document_key": doc["document_key"],
                "school_code": doc["school_code"],
                "school_reviewed": bool(review.get("school_reviewed")),
                "production_approved": bool(review.get("production_approved")),
                "metadata_complete": complete,
                "source_traceable": bool(doc.get("source_url") and doc.get("source_log")),
                "dates_found": len(set(_DATE_FACT_RE.findall(content))),
                "phones_found": len(set(_PHONE_RE.findall(content))),
                "money_facts": len(set(_MONEY_RE.findall(content))),
                "sensitive_findings": sensitive,
                "ocr_recommended": bool((doc.get("quality") or {}).get("ocr_recommended")),
                "status": "engineering_pass" if complete and not sensitive else "needs_review",
            }
        )
    return {
        "checked_at": utc_now(),
        "documents": rows,
        "summary": {
            "documents": len(rows),
            "metadata_complete": sum(1 for row in rows if row["metadata_complete"]),
            "source_traceable": sum(1 for row in rows if row["source_traceable"]),
            "engineering_pass": sum(1 for row in rows if row["status"] == "engineering_pass"),
            "school_reviewed": sum(1 for row in rows if row["school_reviewed"]),
            "production_approved": sum(1 for row in rows if row["production_approved"]),
            "sensitive_findings": len(all_sensitive),
            "ocr_recommended": sum(1 for row in rows if row["ocr_recommended"]),
        },
        "sensitive_findings": all_sensitive,
    }


def write_content_review(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_source_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)
