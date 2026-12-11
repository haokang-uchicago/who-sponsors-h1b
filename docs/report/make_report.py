"""Build the final report PDF from docs/report/final_report.md, and the architecture diagram it uses.

    pip install matplotlib reportlab
    python docs/report/make_report.py

Writes docs/figures/architecture.png and docs/report/final_report.pdf. The markdown is the source of truth;
this script understands only the subset the report uses (headings, paragraphs, bullets, a quote, tables,
images and one code block).
"""
from __future__ import annotations

import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    Image, KeepTogether, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)

HERE = Path(__file__).resolve().parent
FIG = HERE.parent / "figures"
SRC = HERE / "final_report.md"
OUT = HERE / "final_report.pdf"

MAROON = colors.HexColor("#800000")
GREY = colors.HexColor("#555555")
LIGHT = colors.HexColor("#F3EDED")
TEXT, TEXT_2 = "#191919", "#666666"
STAGE_COLORS = ["#dbe9fb", "#b6d5f8", "#84b9f3", "#338ced"]  # one ramp step per stage, light to dark


# ------------------------------------------------------------------ architecture diagram

def architecture_png(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(16, 6.5), dpi=120)
    ax.set_xlim(0, 16)
    ax.set_ylim(0.5, 7.0)
    ax.axis("off")

    def box(x, y, w, h, title, body, stage):
        face = STAGE_COLORS[stage - 1] if stage else "#f2f2f2"
        ink = "#ffffff" if stage == 4 else TEXT
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                    linewidth=0, facecolor=face))
        ax.text(x + w / 2, y + h - 0.28, title, ha="center", va="top", fontsize=13, fontweight="bold", color=ink)
        ax.text(x + w / 2, y + h - 0.72, body, ha="center", va="top", fontsize=10.5, color=ink, linespacing=1.35)

    def arrow(x1, y1, x2, y2):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=16,
                                     linewidth=1.6, color="#666666"))

    # sources
    box(0.2, 4.3, 2.8, 2.5, "Government data", "DOL LCA FY2025–26\nUSCIS Hub FY2021–23\nOFLC wages 2025–26\n(batch, as published)", 0)
    box(0.2, 0.7, 2.8, 2.5, "Job boards", "Greenhouse + Lever\npublic APIs\n55 employers\nevery 15 min", 0)
    # stage 1
    box(3.7, 0.7, 3.2, 6.1, "1  Ingestion + streaming",
        "GCS bucket\nraw/ → bronze/ (parquet)\n\nPoller on GCE (cron)\nraw/jobs/*.json\n\nSpark Structured Streaming\n"
        "(Databricks, every 15 min)\nOPENED / CLOSED / CHANGED\n→ silver/job_posting_event", 1)
    # stage 2
    box(7.6, 3.95, 3.6, 2.85, "2  Batch + operational store",
        "PySpark cleaning → silver/\nEmployer crosswalk (613 rows)\nCloud SQL (MySQL 8.0)\n8 tables, job_posting from the stream", 2)
    # stage 3
    box(7.6, 0.7, 3.6, 2.85, "3  Warehouse + data quality",
        "Snowflake STAGING → MART\nStar schema: 3 facts, 5 dims\n3 serving views\n109 DQ checks, DOL reconciliation", 3)
    # stage 4
    box(11.9, 0.7, 3.9, 6.1, "4  Analytics + serving",
        "app/queries.py\n(one read-only query layer)\n\nStreamlit app, 4 pages\n\nMCP server, 5 tools\n→ Claude\n\nInsight charts", 4)

    arrow(3.0, 5.55, 3.7, 5.55)
    arrow(3.0, 1.95, 3.7, 1.95)
    arrow(6.9, 5.4, 7.6, 5.4)    # bronze -> batch
    arrow(6.9, 2.1, 7.6, 2.1)    # bronze + events -> snowflake
    arrow(9.4, 3.95, 9.4, 3.55)  # crosswalk -> warehouse
    arrow(11.2, 2.1, 11.9, 2.1)  # views -> serving
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ markdown -> PDF

ss = getSampleStyleSheet()
base = ParagraphStyle("base", parent=ss["Normal"], fontName="Helvetica", fontSize=10, leading=13.8, spaceAfter=6)
cell = ParagraphStyle("cell", parent=base, fontSize=8.4, leading=10.6, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
title = ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=MAROON, spaceAfter=2)
subtitle = ParagraphStyle("subtitle", parent=base, fontSize=12, leading=15, textColor=GREY, spaceAfter=2)
meta = ParagraphStyle("meta", parent=base, fontSize=9, leading=12, textColor=GREY, spaceAfter=6)
h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=MAROON, spaceBefore=10, spaceAfter=5)
h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=6, spaceAfter=3)
bullet = ParagraphStyle("bullet", parent=base, leftIndent=14, bulletIndent=3, spaceAfter=3)
quote = ParagraphStyle("quote", parent=base, fontName="Helvetica-Oblique", fontSize=10.5, leading=14.5, leftIndent=12,
                       rightIndent=12, spaceBefore=2, spaceAfter=8, textColor=colors.HexColor("#3a0000"))
code = ParagraphStyle("code", parent=base, fontName="Courier", fontSize=8.3, leading=10.5, leftIndent=8,
                      backColor=colors.HexColor("#f5f5f5"), borderPadding=5, spaceBefore=4, spaceAfter=8)
W = 7.0 * inch


def inline(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*([^*\s][^*]*?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier" size="8.8">\1</font>', text)
    text = re.sub(r"(https?://[^\s)]+)", r'<a href="\1" color="#1a4fa0"><u>\1</u></a>', text)
    return text


def table(rows: list[list[str]]):
    n = len(rows[0])
    lengths = [max(len(r[i]) for r in rows) for i in range(n)]
    total = sum(min(x, 60) + 6 for x in lengths)
    widths = [W * (min(x, 60) + 6) / total for x in lengths]
    data = [[Paragraph(inline(c), cellb if i == 0 else cell) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def image(path: Path, width: float = W):
    from PIL import Image as PILImage

    with PILImage.open(path) as im:
        w, h = im.size
    return Image(str(path), width=width, height=width * h / w)


def images_row(paths: list[Path]):
    """Several images on one markdown line sit side by side, top-aligned."""
    gap = 8
    width = (W - gap * (len(paths) - 1)) / len(paths)
    cells = []
    for k, p in enumerate(paths):
        cells.append(image(p, width))
        if k < len(paths) - 1:
            cells.append("")
    t = Table([cells], colWidths=[width if k % 2 == 0 else gap for k in range(len(cells))])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def build_pdf() -> None:
    lines = SRC.read_text().splitlines()
    story, i, seen_h2 = [], 0, False
    header = []  # lines between the title and the first section
    while i < len(lines):
        line = lines[i]
        if line.startswith("# "):
            story.append(Paragraph(inline(line[2:]), title))
        elif line.startswith("## "):
            seen_h2 = True
            story.append(Paragraph(inline(line[3:]), h1))
        elif line.startswith("### "):
            head = Paragraph(inline(line[4:]), h2)
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            m = re.match(r"!\[(.*?)\]\((.+?)\)", lines[j]) if j < len(lines) else None
            if m:  # keep a sub-heading on the same page as its chart(s)
                paths = [(HERE / x.group(2)).resolve() for x in re.finditer(r"!\[(.*?)\]\((.+?)\)", lines[j])]
                fig = image(paths[0]) if len(paths) == 1 else images_row(paths)
                story.append(KeepTogether([head, fig, Spacer(1, 6)]))
                i = j
            else:
                story.append(head)
        elif line.startswith("```"):
            block = []
            i += 1
            while not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            story.append(Preformatted("\n".join(block), code))
        elif line.startswith("!["):
            paths = [(HERE / m.group(2)).resolve() for m in re.finditer(r"!\[(.*?)\]\((.+?)\)", line)]
            fig = image(paths[0]) if len(paths) == 1 else images_row(paths)
            story.append(KeepTogether([fig, Spacer(1, 6)]))
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[-| :]+\|$", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            story += [table(rows), Spacer(1, 8)]
            continue
        elif line.startswith("- "):
            story.append(Paragraph(inline(line[2:]), bullet, bulletText="•"))
        elif line.startswith("> "):
            story.append(Paragraph(inline(line[2:]), quote))
        elif line.strip():
            if not seen_h2:
                header.append(line)
                style = subtitle if len(header) == 1 else meta
                story.append(Paragraph(inline(line), style))
            else:
                story.append(Paragraph(inline(line), base))
        i += 1

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(0.75 * inch, 0.5 * inch, "Who Sponsors? Final Project Report")
        canvas.drawRightString(7.75 * inch, 0.5 * inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(OUT), pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=0.7 * inch, bottomMargin=0.8 * inch, title="Who Sponsors? Final Report",
                            author="Xinyao Huang, Tingting Wang, Junyisun Cai, Hao Kang")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    architecture_png(FIG / "architecture.png")
    build_pdf()
    print(f"Wrote {FIG / 'architecture.png'} and {OUT}")
