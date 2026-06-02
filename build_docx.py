"""Convert DOCUMENTATION.md → CareerCopilot_AI_Documentation.docx"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor, Inches, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

MD  = Path(__file__).parent / "DOCUMENTATION.md"
OUT = Path(__file__).parent / "CareerCopilot_AI_Documentation.docx"

# ── colour palette ────────────────────────────────────────────────────────────
C_HEADING   = RGBColor(0x1E, 0x29, 0x3B)   # slate-900
C_H2        = RGBColor(0x4F, 0x46, 0xE5)   # indigo-600
C_H3        = RGBColor(0x37, 0x41, 0x51)   # gray-700
C_CODE_BG   = RGBColor(0xF1, 0xF5, 0xF9)   # slate-100
C_CODE_FG   = RGBColor(0x1E, 0x40, 0xAF)   # blue-800
C_TABLE_HDR = RGBColor(0x6E, 0x6E, 0xF5)   # indigo
C_TABLE_ALT = RGBColor(0xF8, 0xFA, 0xFF)   # near-white


def shade_cell(cell, rgb: RGBColor):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd  = OxmlElement("w:shd")
    shd.set(qn("w:val"),   "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"),  f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}")
    tcPr.append(shd)


def set_cell_border(cell, **edges):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = OxmlElement("w:tcBorders")
    for edge in ("top","left","bottom","right","insideH","insideV"):
        tag = OxmlElement(f"w:{edge}")
        if edge in edges:
            tag.set(qn("w:val"),   edges[edge].get("val",   "single"))
            tag.set(qn("w:sz"),    edges[edge].get("sz",    "4"))
            tag.set(qn("w:space"), edges[edge].get("space", "0"))
            tag.set(qn("w:color"), edges[edge].get("color", "auto"))
        else:
            tag.set(qn("w:val"), "none")
        tcBorders.append(tag)
    tcPr.append(tcBorders)


def add_run_with_inline(para, text: str, bold=False, italic=False,
                         font_size=11, color: RGBColor | None = None,
                         mono=False):
    """Add a run, handling **bold** and `code` inline markers."""
    segments = re.split(r"(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)", text)
    for seg in segments:
        if seg.startswith("**") and seg.endswith("**"):
            run = para.add_run(seg[2:-2])
            run.bold = True
        elif seg.startswith("`") and seg.endswith("`"):
            run = para.add_run(seg[1:-1])
            run.font.name = "Courier New"
            run.font.size = Pt(9)
            run.font.color.rgb = C_CODE_FG
        elif seg.startswith("_") and seg.endswith("_"):
            run = para.add_run(seg[1:-1])
            run.italic = True
        else:
            run = para.add_run(seg)
        if bold:        run.bold   = True
        if italic:      run.italic = True
        if mono:        run.font.name = "Courier New"
        if color:       run.font.color.rgb = color
        run.font.size = Pt(font_size)


def build_docx(md_text: str) -> Document:
    doc = Document()

    # ── page margins ──────────────────────────────────────────────────────────
    for section in doc.sections:
        section.top_margin    = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin   = Cm(2.5)
        section.right_margin  = Cm(2.5)

    # ── default body font ─────────────────────────────────────────────────────
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    lines = md_text.splitlines()
    i = 0

    while i < len(lines):
        line = lines[i]

        # ── skip horizontal rules ─────────────────────────────────────────────
        if re.match(r"^-{3,}$", line.strip()):
            i += 1
            continue

        # ── H1 ───────────────────────────────────────────────────────────────
        if line.startswith("# ") and not line.startswith("## "):
            text = line[2:].strip()
            para = doc.add_paragraph()
            para.paragraph_format.space_before = Pt(18)
            para.paragraph_format.space_after  = Pt(8)
            run = para.add_run(text)
            run.bold = True
            run.font.size = Pt(22)
            run.font.color.rgb = C_HEADING
            run.font.name = "Calibri"
            # underline accent
            run.underline = False
            i += 1
            continue

        # ── H2 ───────────────────────────────────────────────────────────────
        if line.startswith("## ") and not line.startswith("### "):
            text = line[3:].strip()
            para = doc.add_paragraph()
            para.paragraph_format.space_before = Pt(16)
            para.paragraph_format.space_after  = Pt(6)
            run = para.add_run(text)
            run.bold = True
            run.font.size = Pt(16)
            run.font.color.rgb = C_H2
            run.font.name = "Calibri"
            i += 1
            continue

        # ── H3 ───────────────────────────────────────────────────────────────
        if line.startswith("### "):
            text = line[4:].strip()
            para = doc.add_paragraph()
            para.paragraph_format.space_before = Pt(12)
            para.paragraph_format.space_after  = Pt(4)
            run = para.add_run(text)
            run.bold = True
            run.font.size = Pt(13)
            run.font.color.rgb = C_H3
            run.font.name = "Calibri"
            i += 1
            continue

        # ── H4 ───────────────────────────────────────────────────────────────
        if line.startswith("#### "):
            text = line[5:].strip()
            para = doc.add_paragraph()
            run = para.add_run(text)
            run.bold = True
            run.italic = True
            run.font.size = Pt(11.5)
            run.font.color.rgb = C_H3
            i += 1
            continue

        # ── Code block ────────────────────────────────────────────────────────
        if line.startswith("```"):
            i += 1
            code_lines = []
            while i < len(lines) and not lines[i].startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # skip closing ```
            if code_lines:
                para = doc.add_paragraph()
                para.paragraph_format.space_before = Pt(4)
                para.paragraph_format.space_after  = Pt(4)
                para.paragraph_format.left_indent  = Inches(0.3)
                # grey background via shading on paragraph
                pPr   = para._p.get_or_add_pPr()
                shd   = OxmlElement("w:shd")
                shd.set(qn("w:val"),   "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"),  "F1F5F9")
                pPr.append(shd)
                run = para.add_run("\n".join(code_lines))
                run.font.name = "Courier New"
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
            continue

        # ── Table ─────────────────────────────────────────────────────────────
        if line.startswith("|"):
            table_lines = []
            while i < len(lines) and lines[i].startswith("|"):
                table_lines.append(lines[i])
                i += 1
            if len(table_lines) < 2:
                continue
            # Parse header + rows (skip separator line)
            rows = []
            for tl in table_lines:
                cells = [c.strip() for c in tl.strip("|").split("|")]
                if all(re.match(r"^[-: ]+$", c) for c in cells):
                    continue  # skip separator
                rows.append(cells)
            if not rows:
                continue
            ncols = len(rows[0])
            tbl = doc.add_table(rows=len(rows), cols=ncols)
            tbl.style = "Table Grid"
            # force column widths
            col_w = Inches(6.0 / ncols)
            for row_idx, row_data in enumerate(rows):
                tr = tbl.rows[row_idx]
                for col_idx, cell_text in enumerate(row_data[:ncols]):
                    cell = tr.cells[col_idx]
                    cell.width = col_w
                    para = cell.paragraphs[0]
                    para.paragraph_format.space_before = Pt(3)
                    para.paragraph_format.space_after  = Pt(3)
                    is_header = row_idx == 0
                    add_run_with_inline(para, cell_text,
                                        bold=(is_header),
                                        font_size=9,
                                        color=RGBColor(0xFF, 0xFF, 0xFF) if is_header else None)
                    if is_header:
                        shade_cell(cell, C_TABLE_HDR)
                    elif row_idx % 2 == 0:
                        shade_cell(cell, C_TABLE_ALT)
            doc.add_paragraph()  # space after table
            continue

        # ── Bullet list (- or *) ──────────────────────────────────────────────
        bullet_m = re.match(r"^(\s*)[*\-]\s+(.+)$", line)
        if bullet_m:
            indent = len(bullet_m.group(1)) // 2
            text   = bullet_m.group(2)
            style_name = "List Bullet" if indent == 0 else "List Bullet 2"
            para = doc.add_paragraph(style=style_name)
            para.paragraph_format.space_before = Pt(1)
            para.paragraph_format.space_after  = Pt(1)
            add_run_with_inline(para, text, font_size=10.5)
            i += 1
            continue

        # ── Numbered list ─────────────────────────────────────────────────────
        num_m = re.match(r"^\s*\d+\.\s+(.+)$", line)
        if num_m:
            para = doc.add_paragraph(style="List Number")
            para.paragraph_format.space_before = Pt(1)
            para.paragraph_format.space_after  = Pt(1)
            add_run_with_inline(para, num_m.group(1), font_size=10.5)
            i += 1
            continue

        # ── Blockquote (>) ────────────────────────────────────────────────────
        if line.startswith("> "):
            text = line[2:].strip()
            para = doc.add_paragraph()
            para.paragraph_format.left_indent  = Inches(0.4)
            para.paragraph_format.space_before = Pt(2)
            para.paragraph_format.space_after  = Pt(2)
            add_run_with_inline(para, text, italic=True, font_size=10.5,
                                 color=RGBColor(0x64, 0x74, 0x8B))
            i += 1
            continue

        # ── Empty line → paragraph break ──────────────────────────────────────
        if not line.strip():
            i += 1
            continue

        # ── Normal paragraph ──────────────────────────────────────────────────
        para = doc.add_paragraph()
        para.paragraph_format.space_before = Pt(2)
        para.paragraph_format.space_after  = Pt(4)
        add_run_with_inline(para, line.strip(), font_size=11)
        i += 1

    return doc


def main():
    md_text = MD.read_text(encoding="utf-8")
    doc = build_docx(md_text)
    doc.save(str(OUT))
    print(f"✓  Saved: {OUT}")
    print(f"   Size:  {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
