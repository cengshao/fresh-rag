"""把 docs/38 的量化评测章节转成可直接并入论文的 DOCX。"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "38-量化评测章节.md"
OUT = ROOT / "results" / "p0" / "第5章-量化评测.docx"
ARCH = ROOT / "docs" / "assets" / "architecture-one-page.png"

BOLD = re.compile(r"\*\*(.+?)\*\*")
CODE = re.compile(r"`(.+?)`")


def set_run_font(run, name: str = "宋体", size: int = 12, bold: bool = False) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)


def add_text_runs(paragraph, text: str, size: int = 12) -> None:
    text = CODE.sub(r"\1", text)
    pos = 0
    for match in BOLD.finditer(text):
        if match.start() > pos:
            set_run_font(paragraph.add_run(text[pos:match.start()]), size=size)
        set_run_font(paragraph.add_run(match.group(1)), size=size, bold=True)
        pos = match.end()
    if pos < len(text):
        set_run_font(paragraph.add_run(text[pos:]), size=size)


def setup(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.8)
    section.right_margin = Cm(2.6)

    normal = doc.styles["Normal"]
    normal.font.name = "宋体"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Pt(24)

    for name, size in (("Heading 1", 18), ("Heading 2", 15), ("Heading 3", 13)):
        style = doc.styles[name]
        style.font.name = "黑体"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(footer.add_run("第 5 章 量化评测"), size=9)


def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    i = start
    while i < len(lines) and lines[i].strip().startswith("|"):
        raw = lines[i].strip().strip("|")
        cells = [c.strip() for c in raw.split("|")]
        if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            rows.append(cells)
        i += 1
    return rows, i


def add_table(doc: Document, rows: list[list[str]], caption: str, table_no: int) -> None:
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.first_line_indent = Pt(0)
    set_run_font(cap.add_run(f"表 5-{table_no}  {caption}"), name="黑体", size=10)
    table = doc.add_table(rows=len(rows), cols=max(len(r) for r in rows))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.first_line_indent = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.0
            run = paragraph.add_run(value.replace("**", "").replace("`", ""))
            set_run_font(run, size=9, bold=(r == 0))
            if r == 0:
                cell._tc.get_or_add_tcPr().append(
                    __import__("docx").oxml.parse_xml(
                        '<w:shd xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                        'w:fill="E8EEF7"/>'
                    )
                )
    doc.add_paragraph()


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    setup(doc)
    doc.core_properties.title = "第5章 量化评测"
    doc.core_properties.author = "Fresh RAG"

    lines = SRC.read_text(encoding="utf-8").splitlines()
    current_heading = "评测"
    table_no = 0
    i = 0
    added_figure = False

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            i += 1
            continue
        if stripped.startswith("> "):
            p = doc.add_paragraph(style="Intense Quote")
            p.paragraph_format.first_line_indent = Pt(0)
            add_text_runs(p, stripped[2:], size=10)
            i += 1
            continue
        if stripped.startswith("# "):
            doc.add_heading(stripped[2:].strip(), level=0)
            i += 1
            continue
        if stripped.startswith("## "):
            current_heading = stripped[3:].strip()
            doc.add_heading(current_heading, level=1)
            i += 1
            continue
        if stripped.startswith("### "):
            current_heading = stripped[4:].strip()
            doc.add_heading(current_heading, level=2)
            i += 1
            continue
        if stripped.startswith("|"):
            rows, i = parse_table(lines, i)
            if rows:
                table_no += 1
                caption = re.sub(r"^5\.\d+\s*", "", current_heading)
                add_table(doc, rows, caption, table_no)
            continue
        if stripped.startswith("```"):
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.left_indent = Cm(1)
            set_run_font(p.add_run("\n".join(code)), name="Consolas", size=9)
            continue
        if stripped.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.first_line_indent = Pt(0)
            add_text_runs(p, stripped[2:])
            i += 1
            continue
        if re.match(r"^\d+\.\s", stripped):
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.first_line_indent = Pt(0)
            add_text_runs(p, re.sub(r"^\d+\.\s", "", stripped))
            i += 1
            continue

        p = doc.add_paragraph()
        add_text_runs(p, stripped)
        if current_heading.startswith("5.1") and not added_figure and ARCH.exists():
            pic = doc.add_paragraph()
            pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic.paragraph_format.first_line_indent = Pt(0)
            pic.add_run().add_picture(str(ARCH), width=Inches(6.2))
            cap = doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap.paragraph_format.first_line_indent = Pt(0)
            set_run_font(cap.add_run("图 5-1  系统总体架构"), name="黑体", size=10)
            added_figure = True
        i += 1

    doc.save(OUT)
    print(f"written {OUT}")


if __name__ == "__main__":
    main()
