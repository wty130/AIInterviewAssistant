import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.modules.interview import evaluation
from app.modules.interview.evaluation import DEGRADED_FEEDBACK, QaRecord, evaluate_interview
from app.modules.interview.models import InterviewReport
from app.modules.interview.reporting import (
    get_interview_report,
    process_interview_report,
    queue_report_if_finished,
    regenerate_interview_report,
)
from app.modules.interview.rubric import KNOWLEDGE_RUBRIC
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate
from app.modules.interview.service import (
    create_interview_session,
    finish_interview_session,
    generate_interview_questions,
    get_interview_session,
    submit_interview_answer,
)

FULL_SCORES = {"relevance": 80, "accuracy": 70, "principleDepth": 60, "technicalDepth": 60, "structure": 90}
SUMMARY = {"overallFeedback": "整体扎实", "strengths": ["表达清晰"], "weaknesses": ["原理不够深入"], "practiceTopics": ["JVM 原理"]}


def _prompt_indexes(prompt: str) -> list[int]:
    return [int(index) for index in re.findall(r"### questionIndex=(\d+)", prompt)]


def _evaluations(indexes, scores=None, shift=0):
    return {
        "evaluations": [
            {
                "questionIndex": index + shift,
                "rubricScores": scores or FULL_SCORES,
                "feedback": f"第 {index} 题评价",
                "strengths": [f"优点{index}"],
                "weaknesses": [f"不足{index}"],
                "referenceAnswer": f"参考答案{index}",
                "keyPoints": ["要点"],
            }
            for index in indexes
        ]
    }


class FakeModel:
    """Answers batch prompts with full scores unless told otherwise, and summary prompts with SUMMARY."""

    def __init__(self, batch_reply=None, summary_reply=None):
        self.batch_prompts: list[str] = []
        self.summary_calls = 0
        self.batch_reply = batch_reply or (lambda prompt, call: _evaluations(_prompt_indexes(prompt)))
        self.summary_reply = summary_reply or (lambda: SUMMARY)

    def __call__(self, _system_prompt, user_prompt):
        if '"evaluations"' in user_prompt:
            self.batch_prompts.append(user_prompt)
            return self.batch_reply(user_prompt, len(self.batch_prompts))
        self.summary_calls += 1
        return self.summary_reply()


def _records(count, follow_up_of=None):
    follow_up_of = follow_up_of or {}
    return [
        QaRecord(
            index=index,
            question=f"问题{index}",
            answer_text=f"回答{index}",
            category="JVM",
            rubric=KNOWLEDGE_RUBRIC,
            parent_index=follow_up_of.get(index),
        )
        for index in range(count)
    ]


class EvaluationEngineTest(unittest.TestCase):
    def test_scores_come_from_weighted_dimensions(self):
        result = evaluate_interview(_records(2), FakeModel())

        # 80*.2 + 70*.3 + 60*.2 + 60*.15 + 90*.15 = 71.5
        self.assertEqual(result.questions[0].score, 72)
        self.assertEqual(result.questions[0].reference_answer, "参考答案0")
        self.assertEqual(result.overall_feedback, "整体扎实")
        self.assertEqual(result.practice_topics, ["JVM 原理"])

    def test_batches_keep_follow_ups_with_their_main_question(self):
        model = FakeModel()
        # Groups of 3 (main + 2 follow-ups): two groups fit a batch of 8, the third starts a new one.
        follow_up_of = {1: 0, 2: 0, 4: 3, 5: 3, 7: 6, 8: 6}
        evaluate_interview(_records(9, follow_up_of), model)

        self.assertEqual([_prompt_indexes(prompt) for prompt in model.batch_prompts], [[0, 1, 2, 3, 4, 5], [6, 7, 8]])
        self.assertIn("（追问，针对 questionIndex=0）", model.batch_prompts[0])

    def test_invalid_output_is_retried_with_the_validation_error(self):
        def reply(prompt, call):
            if call == 1:
                return {"evaluations": [{"questionIndex": 0, "feedback": "缺少 rubricScores"}]}
            return _evaluations(_prompt_indexes(prompt))

        model = FakeModel(batch_reply=reply)
        result = evaluate_interview(_records(1), model)

        self.assertEqual(len(model.batch_prompts), 2)
        self.assertIn("上一次输出不符合要求", model.batch_prompts[1])
        self.assertFalse(result.questions[0].degraded)

    def test_failed_batch_is_split_in_half_and_retried(self):
        def reply(prompt, _call):
            indexes = _prompt_indexes(prompt)
            if len(indexes) > 2:
                raise RuntimeError("context too long")
            return _evaluations(indexes)

        model = FakeModel(batch_reply=reply)
        result = evaluate_interview(_records(4), model)

        self.assertTrue(all(not item.degraded for item in result.questions.values()))
        self.assertEqual(sorted(map(_prompt_indexes, model.batch_prompts[-2:])), [[0, 1], [2, 3]])

    def test_answers_still_failing_after_the_budget_are_degraded_not_guessed(self):
        def reply(_prompt, _call):
            raise RuntimeError("model down")

        model = FakeModel(batch_reply=reply)
        result = evaluate_interview(_records(8), model)

        self.assertTrue(all(item.degraded and item.score is None for item in result.questions.values()))
        self.assertEqual(result.questions[0].feedback, DEGRADED_FEEDBACK)
        # First call plus the retry budget, each with one format retry.
        self.assertLessEqual(len(model.batch_prompts), (1 + evaluation.EVALUATION_EXTRA_CALL_BUDGET) * 2)
        self.assertEqual(model.summary_calls, 0)

    def test_partially_scored_batch_only_retries_the_missing_group(self):
        def reply(prompt, call):
            indexes = _prompt_indexes(prompt)
            return _evaluations(indexes if call > 1 else indexes[:1])

        model = FakeModel(batch_reply=reply)
        result = evaluate_interview(_records(2), model)

        self.assertEqual(_prompt_indexes(model.batch_prompts[-1]), [1])
        self.assertTrue(all(not item.degraded for item in result.questions.values()))

    def test_batch_renumbered_from_one_is_mapped_back(self):
        model = FakeModel(batch_reply=lambda prompt, _call: _evaluations(_prompt_indexes(prompt), shift=1))
        result = evaluate_interview(_records(3), model)

        self.assertEqual(result.questions[2].feedback, "第 2 题评价")
        self.assertEqual(len(model.batch_prompts), 1)

    def test_missing_dimensions_are_not_scored_on_part_of_the_rubric(self):
        partial = {"relevance": 90}
        model = FakeModel(batch_reply=lambda prompt, _call: _evaluations(_prompt_indexes(prompt), scores=partial))
        result = evaluate_interview(_records(1), model)

        self.assertTrue(result.questions[0].degraded)

    def test_summary_failure_falls_back_to_first_point_per_question(self):
        def summary():
            raise RuntimeError("summary down")

        with self.assertLogs("app.modules.interview.evaluation", level="ERROR"):
            result = evaluate_interview(_records(2), FakeModel(summary_reply=summary))

        self.assertEqual(result.strengths, ["优点0", "优点1"])
        self.assertEqual(result.overall_feedback, "")


class InterviewReportJobTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
        pdf_dir = tempfile.TemporaryDirectory()
        self.addCleanup(pdf_dir.cleanup)
        patcher = mock.patch(
            "app.modules.interview.reporting._report_pdf_path", lambda session_id: Path(pdf_dir.name) / f"{session_id}.pdf"
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.db.close()

    def _create_answered_session(self, answer_count=None):
        """A 15 minute skill interview answered in order; the interviewer follows up once on each main question."""
        session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=15, follow_up_count=1))
        reply = {
            "questions": [
                {"stage": "technical", "question": f"技术问题{i}", "category": "JVM"} for i in range(session.question_count)
            ]
        }
        generate_interview_questions(self.db, session.id, ai_chat=lambda *_: reply)

        def follow_up_once(*_):
            return {"needFollowUp": True, "question": "能再深入讲讲原理吗？"}

        queued = False
        answered = 0
        while answer_count is None or answered < answer_count:
            detail = get_interview_session(self.db, session.id)
            answered_ids = {answer.question_id for answer in detail.answers}
            pending = [question for question in detail.questions if question.id not in answered_ids]
            if not pending:
                break
            submit_interview_answer(
                self.db, session.id, InterviewAnswerCreate(question_id=pending[0].id, answer_text="我的回答"), ai_chat=follow_up_once
            )
            answered += 1
            queued = queue_report_if_finished(self.db, session.id)
        return session, get_interview_session(self.db, session.id).questions, queued

    def test_last_answer_queues_the_report_and_the_job_scores_every_scored_question(self):
        session, questions, queued = self._create_answered_session()
        self.assertTrue(queued)
        self.assertEqual(self._report().status, "pending")

        model = FakeModel()
        process_interview_report(self.db, session.id, ai_chat=model)
        report, needs_job = get_interview_report(self.db, session.id)

        self.assertFalse(needs_job)
        self.assertEqual(report.status, "ready")
        # Intro and reverse are answered but never sent to the model.
        sent = [index for prompt in model.batch_prompts for index in _prompt_indexes(prompt)]
        self.assertNotIn(questions[0].sort_order, sent)
        self.assertNotIn(questions[-1].sort_order, sent)
        self.assertEqual(report.overall_score, 72)
        self.assertEqual(report.answered_count, len(questions))
        self.assertTrue(report.question_reviews[0].unscored)
        self.assertIsNone(report.question_reviews[0].score)
        self.assertEqual(report.question_reviews[1].reference_answer, f"参考答案{questions[1].sort_order}")
        self.assertEqual([item.category for item in report.category_scores], ["JVM"])
        self.assertEqual(report.overall_feedback, "整体扎实")
        # Scores are written back to the answers and the session.
        detail = get_interview_session(self.db, session.id)
        self.assertEqual(detail.overall_score, 72)
        self.assertEqual(next(a for a in detail.answers if a.question_id == questions[1].id).score, 72)
        # The evaluation prompt includes the interview context.
        self.assertIn("目标岗位", model.batch_prompts[0])

    def test_finishing_early_reports_only_the_answered_questions(self):
        session, questions, queued = self._create_answered_session(answer_count=3)
        self.assertFalse(queued)

        finish_interview_session(self.db, session.id)
        report, needs_job = get_interview_report(self.db, session.id)
        self.assertTrue(needs_job)
        process_interview_report(self.db, session.id, ai_chat=FakeModel())
        report, _ = get_interview_report(self.db, session.id)

        self.assertEqual(get_interview_session(self.db, session.id).status, "finished")
        self.assertEqual(report.answered_count, 3)
        self.assertEqual(report.question_count, len(questions))

    def test_unexpected_errors_mark_the_report_failed_and_it_can_be_regenerated(self):
        session, _, _ = self._create_answered_session()
        with (
            mock.patch("app.modules.interview.reporting.evaluate_interview", side_effect=RuntimeError("boom")),
            self.assertLogs("app.modules.interview.reporting", level="ERROR"),
        ):
            process_interview_report(self.db, session.id, ai_chat=FakeModel())

        self.assertEqual(self._report().status, "failed")
        self.assertIn("boom", self._report().error_message)

        report, needs_job = regenerate_interview_report(self.db, session.id)
        self.assertTrue(needs_job)
        self.assertEqual(report.status, "pending")
        process_interview_report(self.db, session.id, ai_chat=FakeModel())
        self.assertEqual(self._report().status, "ready")

    def test_degraded_answers_are_left_out_of_the_average(self):
        session, _, _ = self._create_answered_session()

        def reply(prompt, _call):
            indexes = _prompt_indexes(prompt)
            # Only the first group (main question + follow-up) is ever scored.
            return _evaluations([index for index in indexes if index <= 2])

        process_interview_report(self.db, session.id, ai_chat=FakeModel(batch_reply=reply))
        report, _ = get_interview_report(self.db, session.id)

        self.assertGreater(report.degraded_count, 0)
        self.assertEqual(report.overall_score, 72)
        degraded = [review for review in report.question_reviews if review.degraded]
        self.assertTrue(all(review.score is None for review in degraded))

    def test_report_json_is_serializable(self):
        session, _, _ = self._create_answered_session()
        process_interview_report(self.db, session.id, ai_chat=FakeModel())

        json.dumps(self._report().report_json, ensure_ascii=False)

    def _report(self) -> InterviewReport:
        self.db.expire_all()
        return self.db.query(InterviewReport).one()


if __name__ == "__main__":
    unittest.main()
