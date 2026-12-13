"""The downloadable PDF of one report analysis, in the same three parts as on the screen."""
from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape

_FLAG_WORDS = {"HIGH": "Above the range", "LOW": "Below the range", "NORMAL": "Within the range", "NOT_COMPARED": "No range in the report"}


def _safe(text: Any) -> str:
    """The built-in PDF fonts know Western characters only. Escaped, because Paragraph reads markup."""
    value = str(text if text is not None else "").replace("μ", "µ").replace("’", "'").replace("–", "-").replace("—", "-")
    return escape(value.encode("cp1252", errors="replace").decode("cp1252"))


def build_analysis_pdf(analysis: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontSize=9.5, leading=13)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11)
    note = ParagraphStyle("note", parent=body, textColor=colors.HexColor("#92400E"), backColor=colors.HexColor("#FEF3C7"), borderPadding=6, spaceBefore=6, spaceAfter=8)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=12.5, spaceBefore=12, spaceAfter=4, textColor=colors.HexColor("#111827"))

    parts = [
        Paragraph("SMARTCARE report check", base["Title"]),
        Paragraph(
            ", ".join(
                x
                for x in (
                    f"Laboratory: {_safe(analysis.get('laboratory') or 'not found in the text')}",
                    f"report date: {_safe(analysis.get('report_date') or 'not found in the text')}",
                    f"checked on {_safe(str(analysis.get('created_at') or '')[:10])}",
                )
            ),
            body,
        ),
        Paragraph("This is not a medical report and not a diagnosis. It was made by a computer program from the text you supplied. Compare every value with the original.", note),
    ]
    if analysis.get("reading_note"):
        parts.append(Paragraph(_safe(analysis["reading_note"]), note))

    parts.append(Paragraph("1. What the report says, and 2. comparison with its own ranges", h2))
    rows = [[Paragraph(f"<b>{t}</b>", cell) for t in ("Test", "Result", "Range printed in the report", "Comparison")]]
    marks = []
    for i, p in enumerate(analysis.get("extracted_parameters") or [], 1):
        flag = p.get("flagged_result")
        value = p.get("extracted_value")
        if isinstance(value, float) and value.is_integer():
            value = int(value)  # 250000, not 250000.0 and not 2.5e+05
        rows.append([
            Paragraph(_safe(p.get("test_name")), cell),
            Paragraph(_safe(f"{value} {p.get('unit') or ''}"), cell),
            Paragraph(_safe(p.get("reference_range") or "Not printed"), cell),
            Paragraph(_FLAG_WORDS.get(flag, "No range in the report"), cell),
        ])
        if flag in {"HIGH", "LOW"}:
            marks.append(("BACKGROUND", (3, i), (3, i), colors.HexColor("#FEE2E2")))
    if len(rows) == 1:
        parts.append(Paragraph("No laboratory values were recognised in the text.", body))
    else:
        table = Table(rows, colWidths=[55 * mm, 38 * mm, 45 * mm, 36 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FF")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            *marks,
        ]))
        parts.append(table)

    parts.append(Paragraph("3. Explanation", h2))
    by_ai = analysis.get("explanation_source") == "gemini"
    parts.append(Paragraph("<i>Written by an AI model (Google Gemini). It can contain mistakes.</i>" if by_ai else "<i>General texts about the tests, from SMARTCARE's own list. Not written by AI.</i>", body))
    parts.append(Spacer(1, 3 * mm))
    if by_ai:
        parts.extend(Paragraph(_safe(line), body) for line in str(analysis.get("ai_explanation") or "").splitlines() if line.strip())
    else:
        parts.append(Paragraph(_safe(analysis.get("ai_explanation")), body))
        for p in analysis.get("extracted_parameters") or []:
            if p.get("explanation"):
                parts.append(Paragraph(f"<b>{_safe(p['test_name'])}</b>: {_safe(p['explanation'])}", body))
    parts.append(Spacer(1, 4 * mm))
    parts.append(Paragraph("Please talk to a doctor about your results. In an emergency call 112 or 108.", body))

    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm, title="SMARTCARE report check", author="SMARTCARE").build(parts)
    return out.getvalue()
