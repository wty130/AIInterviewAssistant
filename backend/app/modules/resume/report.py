from __future__ import annotations

from io import BytesIO
from pathlib import Path
from re import sub
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException, status
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.modules.resume.models import Resume, ResumeAnalysis

REPORT_FILENAME = "resume-analysis-report.pdf"
_FONT_NAME = "Helvetica"
_BOLD_FONT_NAME = "Helvetica-Bold"


def export_resume_analysis_report_pdf(db: Session, resume_id: str) -> bytes:
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")

    analysis = (
        db.query(ResumeAnalysis)
        .filter(ResumeAnalysis.resume_id == resume_id)
        .order_by(ResumeAnalysis.created_at.desc())
        .first()
    )
    if not analysis or not analysis.result_json or analysis.error_message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume analysis not found")

    return build_resume_analysis_report_pdf(resume, analysis)


def build_resume_analysis_report_filename(resume: Resume, analysis: ResumeAnalysis) -> str:
    stem = Path(resume.file_name or "resume").stem
    normalized_stem = sub(r"[^\w\u4e00-\u9fff]+", "-", stem, flags=0).strip("-")
    normalized_stem = normalized_stem or "resume"
    date_part = analysis.created_at.strftime("%Y%m%d") if analysis.created_at else "unknown-date"
    return f"{normalized_stem}-{date_part}-简历分析报告.pdf"


def build_content_disposition(filename: str) -> str:
    ascii_fallback = quote(filename, safe="").replace("%", "")
    ascii_fallback = sub(r"[^A-Za-z0-9._-]+", "-", ascii_fallback).strip("-") or REPORT_FILENAME
    encoded_filename = quote(filename, safe="")
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_filename}'


def build_resume_analysis_report_pdf(resume: Resume, analysis: ResumeAnalysis) -> bytes:
    _register_chinese_font()
    result = analysis.result_json if isinstance(analysis.result_json, dict) else {}

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="AI Resume Analysis Report",
    )

    styles = _build_styles()
    story: list[Any] = [
        Paragraph("AI 简历分析报告", styles["title"]),
        Spacer(1, 6 * mm),
        _build_meta_table(resume, analysis, result, styles),
        Spacer(1, 7 * mm),
        Paragraph("核心评价", styles["section"]),
        Paragraph(_as_text(result.get("summary"), "暂无核心评价。"), styles["body"]),
        Spacer(1, 5 * mm),
    ]

    strengths = _as_text_list(result.get("strengths"))
    if strengths:
        story.extend([Paragraph("优势亮点", styles["section"]), _build_bullet_list(strengths, styles), Spacer(1, 5 * mm)])

    dimensions = _as_dict_list(result.get("dimensions"))
    if dimensions:
        story.extend([Paragraph("维度评分", styles["section"]), _build_dimensions_table(dimensions, styles), Spacer(1, 5 * mm)])

    suggestions = _as_dict_list(result.get("suggestions"))
    if suggestions:
        story.extend([Paragraph("改进建议", styles["section"]), _build_suggestions_table(suggestions, styles)])

    doc.build(story)
    return buffer.getvalue()


def _register_chinese_font() -> None:
    global _FONT_NAME, _BOLD_FONT_NAME

    if _FONT_NAME == "SimSun":
        return

    font_path = Path("C:/Windows/Fonts/simsun.ttc")
    if not font_path.exists():
        return

    try:
        pdfmetrics.registerFont(TTFont("SimSun", str(font_path)))
        _FONT_NAME = "SimSun"
        _BOLD_FONT_NAME = "SimSun"
    except Exception:
        _FONT_NAME = "Helvetica"
        _BOLD_FONT_NAME = "Helvetica-Bold"


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=base["Title"],
            fontName=_BOLD_FONT_NAME,
            fontSize=20,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#1f2937"),
            spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "ReportSection",
            parent=base["Heading2"],
            fontName=_BOLD_FONT_NAME,
            fontSize=13,
            leading=18,
            textColor=colors.HexColor("#334155"),
            spaceBefore=4,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "ReportBody",
            parent=base["BodyText"],
            fontName=_FONT_NAME,
            fontSize=10,
            leading=16,
            textColor=colors.HexColor("#475569"),
        ),
        "cell": ParagraphStyle(
            "ReportCell",
            parent=base["BodyText"],
            fontName=_FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#475569"),
        ),
        "cellStrong": ParagraphStyle(
            "ReportCellStrong",
            parent=base["BodyText"],
            fontName=_BOLD_FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#1f2937"),
        ),
    }


def _build_meta_table(
    resume: Resume,
    analysis: ResumeAnalysis,
    result: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> Table:
    score = result.get("overallScore") or analysis.overall_score or "-"
    created_at = analysis.created_at.strftime("%Y-%m-%d %H:%M") if analysis.created_at else "-"
    rows = [
        ["简历文件", resume.file_name, "综合评分", f"{score}/100" if isinstance(score, int) else str(score)],
        ["分析时间", created_at, "分析状态", "已完成"],
    ]
    return _styled_table(_paragraph_rows(rows, styles), [28 * mm, 72 * mm, 28 * mm, 40 * mm])


def _build_dimensions_table(dimensions: list[dict[str, Any]], styles: dict[str, ParagraphStyle]) -> Table:
    rows: list[list[Any]] = [["维度", "评分", "评价"]]
    for dimension in dimensions:
        rows.append(
            [
                _as_text(dimension.get("name"), "-"),
                str(dimension.get("score", "-")),
                _as_text(dimension.get("comment"), "-"),
            ]
        )
    return _styled_table(_paragraph_rows(rows, styles), [42 * mm, 24 * mm, 102 * mm], has_header=True)


def _build_suggestions_table(suggestions: list[dict[str, Any]], styles: dict[str, ParagraphStyle]) -> Table:
    rows: list[list[Any]] = [["优先级", "类型", "建议"]]
    for suggestion in suggestions:
        title = _as_text(suggestion.get("title"), "-")
        detail = _as_text(suggestion.get("detail"), "")
        rows.append(
            [
                _as_text(suggestion.get("priority"), "-"),
                _as_text(suggestion.get("type"), "-"),
                f"{title}\n{detail}" if detail else title,
            ]
        )
    return _styled_table(_paragraph_rows(rows, styles), [28 * mm, 32 * mm, 108 * mm], has_header=True)


def _build_bullet_list(items: list[str], styles: dict[str, ParagraphStyle]) -> Table:
    rows = [["-", item] for item in items]
    table = Table(_paragraph_rows(rows, styles), colWidths=[6 * mm, 162 * mm], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table


def _styled_table(rows: list[list[Any]], col_widths: list[float], has_header: bool = False) -> Table:
    # splitInRow lets a cell taller than a page (e.g. a long interview answer) continue on the next page.
    table = Table(rows, colWidths=col_widths, hAlign="LEFT", splitInRow=1)
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if has_header:
        commands.extend(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ]
        )
    table.setStyle(TableStyle(commands))
    return table


def _paragraph_rows(rows: list[list[Any]], styles: dict[str, ParagraphStyle]) -> list[list[Any]]:
    converted = []
    for row_index, row in enumerate(rows):
        style = styles["cellStrong"] if row_index == 0 else styles["cell"]
        converted.append([cell if hasattr(cell, "wrap") else Paragraph(_escape_text(str(cell)), style) for cell in row])
    return converted


def _as_text(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text or fallback


def _as_text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_as_text(item) for item in value if _as_text(item)]


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _escape_text(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
