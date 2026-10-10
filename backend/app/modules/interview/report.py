from __future__ import annotations

from io import BytesIO
from pathlib import Path
from re import sub
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from app.modules.interview.models import InterviewReport, InterviewSession
from app.modules.interview.rubric import ALL_DIMENSIONS
from app.modules.resume.report import (
    _as_text,
    _build_bullet_list,
    _build_styles,
    _paragraph_rows,
    _register_chinese_font,
    _styled_table,
)

INTERVIEW_REPORT_FILENAME = "interview-review-report.pdf"


def build_interview_report_filename(session: InterviewSession, report: InterviewReport | None) -> str:
    stem = Path(session.target_role or "interview").stem
    normalized_stem = sub(r"[^\w\u4e00-\u9fff]+", "-", stem, flags=0).strip("-")
    normalized_stem = normalized_stem or "interview"
    created_at = report.created_at if report else session.updated_at
    date_part = created_at.strftime("%Y%m%d") if created_at else "unknown-date"
    return f"{normalized_stem}-{date_part}-面试复盘报告.pdf"


def build_interview_report_pdf(session: InterviewSession, report_data: dict[str, Any]) -> bytes:
    _register_chinese_font()
    styles = _build_styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="AI Interview Review Report",
    )

    story: list[Any] = [
        Paragraph("AI 面试复盘报告", styles["title"]),
        Spacer(1, 6 * mm),
        _build_interview_meta_table(session, report_data, styles),
        Spacer(1, 7 * mm),
        Paragraph("整体总结", styles["section"]),
        Paragraph(_as_text(report_data.get("summary"), "暂无整体总结。"), styles["body"]),
        Spacer(1, 5 * mm),
    ]
    overall_feedback = _as_text(report_data.get("overall_feedback"), "")
    if overall_feedback:
        story.extend([Paragraph("综合评价", styles["section"]), Paragraph(overall_feedback, styles["body"]), Spacer(1, 5 * mm)])

    category_scores = [item for item in report_data.get("category_scores") or [] if isinstance(item, dict)]
    if category_scores:
        category_table = _build_category_table(category_scores, styles)
        story.extend([Paragraph("分类得分", styles["section"]), category_table, Spacer(1, 5 * mm)])

    rubric_averages = report_data.get("rubric_averages") or {}
    if isinstance(rubric_averages, dict) and rubric_averages:
        story.extend([Paragraph("能力维度", styles["section"]), _build_rubric_table(rubric_averages, styles), Spacer(1, 5 * mm)])

    strengths = _as_string_list(report_data.get("strengths"))
    weaknesses = _as_string_list(report_data.get("weaknesses"))
    practice_topics = _as_string_list(report_data.get("practice_topics"))
    if strengths:
        story.extend([Paragraph("主要亮点", styles["section"]), _build_bullet_list(strengths, styles), Spacer(1, 5 * mm)])
    if weaknesses:
        story.extend([Paragraph("薄弱点", styles["section"]), _build_bullet_list(weaknesses, styles), Spacer(1, 5 * mm)])
    if practice_topics:
        story.extend([Paragraph("练习主题", styles["section"]), _build_bullet_list(practice_topics, styles), Spacer(1, 5 * mm)])

    question_reviews = [item for item in report_data.get("question_reviews", []) if isinstance(item, dict)]
    if question_reviews:
        story.append(Paragraph("逐题复盘", styles["section"]))
        for index, review in enumerate(question_reviews, start=1):
            story.extend(_build_question_review_story(index, review, styles))

    doc.build(story)
    return buffer.getvalue()


def _build_interview_meta_table(
    session: InterviewSession,
    report_data: dict[str, Any],
    styles: dict,
) -> Table:
    score = report_data.get("overall_score")
    answered_count = report_data.get("answered_count", "-")
    question_count = report_data.get("question_count", "-")
    created_at = session.created_at.strftime("%Y-%m-%d %H:%M") if session.created_at else "-"
    rows = [
        ["目标岗位", session.target_role, "综合评分", f"{score}/100" if isinstance(score, int) else "-"],
        ["难度", session.difficulty, "完成题目", f"{answered_count}/{question_count}"],
        ["面试时间", created_at, "状态", "已完成"],
    ]
    return _styled_table(_paragraph_rows(rows, styles), [28 * mm, 72 * mm, 28 * mm, 40 * mm])


def _build_rubric_table(rubric_averages: dict[str, Any], styles: dict) -> Table:
    rows = [["维度", "平均分"]]
    for key, dimension in ALL_DIMENSIONS.items():
        if key in rubric_averages:
            rows.append([dimension.label, str(rubric_averages[key])])
    return _styled_table(_paragraph_rows(rows, styles), [92 * mm, 76 * mm], has_header=True)


def _build_category_table(category_scores: list[dict[str, Any]], styles: dict) -> Table:
    rows = [["类别", "平均分", "题数"]]
    for item in category_scores:
        rows.append([_as_text(item.get("category"), "-"), str(item.get("score", "-")), str(item.get("count", "-"))])
    return _styled_table(_paragraph_rows(rows, styles), [92 * mm, 40 * mm, 36 * mm], has_header=True)


def _build_question_review_story(index: int, review: dict[str, Any], styles: dict) -> list[Any]:
    score = review.get("score")
    title = f"第 {index} 题"
    if isinstance(score, int):
        title = f"{title}｜{score} 分"
    elif review.get("unscored"):
        title = f"{title}｜不计分"
    rows = [
        ["问题", _as_text(review.get("question"), "-")],
        ["你的回答", _as_text(review.get("answer_text"), "暂无回答记录。")],
        ["AI 评价", _as_text(review.get("feedback"), "暂无评价。")],
    ]
    reference_answer = _as_text(review.get("reference_answer"), "")
    if reference_answer:
        rows.append(["参考答案", reference_answer])
    key_points = _as_string_list(review.get("key_points"))
    if key_points:
        rows.append(["核心要点", "；".join(key_points)])
    follow_up = _as_text(review.get("follow_up_question"), "")
    if follow_up:
        rows.append(["追问", follow_up])
    story: list[Any] = [
        Paragraph(title, styles["section"]),
        _styled_table(_paragraph_rows(rows, styles), [26 * mm, 142 * mm]),
        Spacer(1, 4 * mm),
    ]
    return story


def _as_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]
