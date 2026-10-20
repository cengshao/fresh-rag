"""多格式文档解析与清洗：PDF / Word / Excel / 网页 / 纯文本。"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)

_HEADER_NOISE = re.compile(
    r"^\s*(第\s*\d+\s*页|共\s*\d+\s*页|page\s*\d+(\s*of\s*\d+)?|\d{1,3})\s*$",
    re.IGNORECASE,
)
_MULTI_BLANK = re.compile(r"\n{3,}")
_SPACES = re.compile(r"[ \t\u3000]{2,}")


@dataclass
class Block:
    text: str
    page_no: int = 0
    heading: str = ""


@dataclass
class Document:
    blocks: list[Block] = field(default_factory=list)
    title_hint: str = ""

    @property
    def char_count(self) -> int:
        return sum(len(b.text) for b in self.blocks)


def clean_text(raw: str) -> str:
    lines = []
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _SPACES.sub(" ", line).strip()
        if not line or _HEADER_NOISE.match(line):
            continue
        lines.append(line)
    return _MULTI_BLANK.sub("\n\n", "\n".join(lines)).strip()


def _parse_markdown(text: str) -> list[Block]:
    blocks: list[Block] = []
    stack: list[tuple[int, str]] = []
    buffer: list[str] = []

    def flush() -> None:
        body = clean_text("\n".join(buffer))
        if body:
            blocks.append(Block(text=body, heading=" > ".join(h for _, h in stack)))
        buffer.clear()

    for line in text.split("\n"):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            level = len(m.group(1))
            title = m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            buffer.append(line)
    flush()
    return blocks


def _parse_pdf(path: Path) -> list[Block]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("缺少 pypdf 依赖，无法解析 PDF") from exc

    reader = PdfReader(str(path))
    blocks: list[Block] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            logger.warning("PDF 第 %s 页解析失败: %s", idx, exc)
            continue
        text = clean_text(text)
        if len(text) < 5:
            continue
        # 用页面首行作为标题上下文
        first_line = text.split("\n")[0][:40]
        blocks.append(Block(text=text, page_no=idx, heading=first_line if len(first_line) < 30 else ""))
    return blocks


def _parse_docx(path: Path) -> list[Block]:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("缺少 python-docx 依赖，无法解析 Word 文档") from exc

    document = docx.Document(str(path))
    blocks: list[Block] = []
    stack: list[tuple[int, str]] = []
    buf: list[str] = []

    def flush() -> None:
        body = clean_text("\n".join(buf))
        if body:
            blocks.append(Block(text=body, heading=" > ".join(h for _, h in stack)))
        buf.clear()

    for para in document.paragraphs:
        text = (para.text or "").strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style else ""
        if style.startswith("heading") or style.startswith("标题"):
            flush()
            digits = re.findall(r"\d+", style)
            level = int(digits[0]) if digits else 1
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
        else:
            buf.append(text)
    flush()

    for table in document.tables:
        rows = []
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            blocks.append(
                Block(text=clean_text("\n".join(rows)), heading=" > ".join(h for _, h in stack) or "表格")
            )
    return blocks


def _parse_xlsx(path: Path) -> list[Block]:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    blocks: list[Block] = []
    for sheet in wb.worksheets:
        rows: list[str] = []
        header: list[str] = []
        for row in sheet.iter_rows(values_only=True):
            values = ["" if v is None else str(v).strip() for v in row]
            if not any(values):
                continue
            if not header:
                header = values
                continue
            pairs = [
                f"{header[i] or f'列{i+1}'}：{values[i]}"
                for i in range(min(len(header), len(values)))
                if values[i]
            ]
            if pairs:
                rows.append("；".join(pairs))
        if rows:
            blocks.append(Block(text=clean_text("\n".join(rows)), heading=sheet.title))
    wb.close()
    return blocks


def _parse_csv(path: Path) -> list[Block]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gbk", "utf-8"):
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise RuntimeError("CSV 编码无法识别，请另存为 UTF-8")

    reader = csv.reader(io.StringIO(content))
    rows = list(reader)
    if not rows:
        return []
    header = rows[0]
    lines = []
    for row in rows[1:]:
        pairs = [
            f"{header[i] if i < len(header) else f'列{i+1}'}：{cell}"
            for i, cell in enumerate(row)
            if cell.strip()
        ]
        if pairs:
            lines.append("；".join(pairs))
    return [Block(text=clean_text("\n".join(lines)), heading=path.stem)] if lines else []


def _parse_html(path: Path) -> list[Block]:
    from bs4 import BeautifulSoup

    raw = path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    blocks: list[Block] = []
    current_heading = title
    buf: list[str] = []

    def flush() -> None:
        body = clean_text("\n".join(buf))
        if body:
            blocks.append(Block(text=body, heading=current_heading))
        buf.clear()

    for node in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "div"]):
        if node.find(["p", "li", "td", "div"]):
            continue
        text = node.get_text(" ", strip=True)
        if not text:
            continue
        if node.name in ("h1", "h2", "h3", "h4"):
            flush()
            current_heading = text
        else:
            buf.append(text)
    flush()
    return blocks


def _parse_plain(path: Path) -> list[Block]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="ignore")
    if path.suffix.lower() in (".md", ".markdown"):
        return _parse_markdown(text)
    return [Block(text=clean_text(text), heading=path.stem)]


def load_document(path: str | Path) -> Document:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在: {p}")
    suffix = p.suffix.lower()

    if suffix == ".pdf":
        blocks = _parse_pdf(p)
    elif suffix in (".docx",):
        blocks = _parse_docx(p)
    elif suffix in (".xlsx", ".xlsm"):
        blocks = _parse_xlsx(p)
    elif suffix == ".csv":
        blocks = _parse_csv(p)
    elif suffix in (".html", ".htm"):
        blocks = _parse_html(p)
    elif suffix in (".txt", ".md", ".markdown", ".json"):
        blocks = _parse_plain(p)
    elif suffix == ".doc":
        raise RuntimeError("旧版 .doc 格式不支持，请另存为 .docx 后上传")
    else:
        raise RuntimeError(f"不支持的文件类型: {suffix}")

    doc = Document(blocks=[b for b in blocks if b.text.strip()], title_hint=p.stem)
    if not doc.blocks:
        raise RuntimeError("未从文档中提取到有效文本，可能是扫描件或空文件")
    logger.info("文档解析完成 %s blocks=%s chars=%s", p.name, len(doc.blocks), doc.char_count)
    return doc
