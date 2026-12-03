"""Markdown evidence memo -> PDF.

The memo is generated from evidence records, so the PDF is just a presentation
of the same cited facts. It is deliberately dependency-light: ReportLab, no
headless browser, no network.
"""

from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

_INLINE_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def _inline(text: str) -> str:
    """Escape XML, then apply the small inline subset the memo generator uses."""
    out = escape(text)
    # Standard PDF fonts use WinAnsi; keep the memo readable without embedding a
    # Unicode font just for a handful of symbols.
    out = out.replace("₹", "Rs ").replace("—", "-").replace("–", "-")
    out = _INLINE_CODE.sub(r'<font name="Courier">\1</font>', out)
    out = _BOLD.sub(r"<b>\1</b>", out)
    out = _ITALIC.sub(r"<i>\1</i>", out)
    return out


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "MemoTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=colors.HexColor("#10202c"),
            spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "MemoH2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#0f5f66"),
            spaceBefore=10,
            spaceAfter=4,
        ),
        "h3": ParagraphStyle(
            "MemoH3",
            parent=base["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor("#264653"),
            spaceBefore=7,
            spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "MemoBody",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#1b2733"),
            spaceAfter=4,
        ),
        "bullet": ParagraphStyle(
            "MemoBullet",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            leftIndent=12,
            bulletIndent=3,
            textColor=colors.HexColor("#1b2733"),
            spaceAfter=2,
        ),
        "small": ParagraphStyle(
            "MemoSmall",
            parent=base["BodyText"],
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#63707c"),
        ),
    }


def _footer(canvas, doc) -> None:  # pragma: no cover - drawing callback
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#63707c"))
    canvas.drawString(
        18 * mm,
        12 * mm,
        "Skeaberg — research output, not investment advice. Figures are point-in-time evidence.",
    )
    canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"page {doc.page}")
    canvas.restoreState()


def memo_to_pdf(markdown: str) -> bytes:
    """Render a memo Markdown string to PDF bytes."""
    styles = _styles()
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title="Skeaberg research memo",
        author="Skeaberg terminal",
        subject="Evidence-backed research memo",
    )

    story = []
    title_seen = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            story.append(Spacer(1, 3))
            continue
        if stripped == "---":
            story.append(Spacer(1, 2))
            story.append(HRFlowable(width="100%", thickness=0.4, color=colors.HexColor("#c8d2da")))
            story.append(Spacer(1, 4))
            continue
        if stripped.startswith("# "):
            story.append(Paragraph(_inline(stripped[2:]), styles["title"]))
            title_seen = True
            continue
        if stripped.startswith("## "):
            story.append(Paragraph(_inline(stripped[3:]), styles["h2"]))
            continue
        if stripped.startswith("### "):
            story.append(Paragraph(_inline(stripped[4:]), styles["h3"]))
            continue
        if stripped.startswith("- "):
            story.append(
                Paragraph(_inline(stripped[2:]), styles["bullet"], bulletText="•")
            )
            continue
        if stripped.startswith("> "):
            story.append(Paragraph(_inline(stripped[2:]), styles["small"]))
            continue
        story.append(Paragraph(_inline(stripped), styles["body"]))

    if not title_seen:
        story.insert(0, Paragraph("Skeaberg research memo", styles["title"]))

    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
