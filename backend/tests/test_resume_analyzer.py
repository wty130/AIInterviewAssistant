import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.modules.ai.prompts import RESUME_ANALYSIS_SYSTEM_PROMPT
from app.modules.resume.analyzer import (
    ANALYSIS_MAX_ATTEMPTS,
    list_unfinished_resume_ids,
    process_resume_analysis,
    queue_resume_analysis,
)
from app.modules.resume.models import Resume, ResumeAnalysis

ANALYSIS_RESULT = {"overallScore": 82, "summary": "经验扎实", "dimensions": [], "strengths": [], "suggestions": []}


class ResumeAnalyzerTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()
        self.sleeps: list[float] = []

    def tearDown(self):
        self.db.close()

    def test_resume_analysis_prompt_does_not_request_interview_questions(self):
        self.assertNotIn("interviewQuestions", RESUME_ANALYSIS_SYSTEM_PROMPT)
        self.assertIn("维度最多 4 个", RESUME_ANALYSIS_SYSTEM_PROMPT)
        self.assertIn("建议最多 4 条", RESUME_ANALYSIS_SYSTEM_PROMPT)

    def test_successful_analysis_persists_result_and_usage(self):
        resume = self._add_resume(status="queued")

        process_resume_analysis(
            self.db, resume.id, analyze=lambda _text: (ANALYSIS_RESULT, {"total_tokens": 300}), sleep=self.sleeps.append
        )

        loaded = self._resume(resume.id)
        analysis = self._analysis(resume.id)
        self.assertEqual(loaded.status, "analyzed")
        self.assertEqual(loaded.analysis_attempts, 1)
        self.assertEqual(analysis.overall_score, 82)
        self.assertEqual(analysis.usage_json, {"total_tokens": 300})
        self.assertIsNone(analysis.error_message)
        self.assertEqual(self.sleeps, [])

    def test_failed_attempts_are_retried_until_success(self):
        resume = self._add_resume(status="queued")
        outcomes = [RuntimeError("timeout"), RuntimeError("429 rate limited"), (ANALYSIS_RESULT, None)]

        def flaky_analyze(_text):
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        process_resume_analysis(self.db, resume.id, analyze=flaky_analyze, sleep=self.sleeps.append)

        loaded = self._resume(resume.id)
        self.assertEqual(loaded.status, "analyzed")
        self.assertEqual(loaded.analysis_attempts, 3)
        self.assertEqual(self.sleeps, [5, 15])
        self.assertIsNone(self._analysis(resume.id).error_message)

    def test_resume_is_marked_failed_after_last_attempt(self):
        resume = self._add_resume(status="queued")
        calls: list[str] = []

        def failing_analyze(text):
            calls.append(text)
            raise RuntimeError("Free quota exhausted")

        process_resume_analysis(self.db, resume.id, analyze=failing_analyze, sleep=self.sleeps.append)

        loaded = self._resume(resume.id)
        self.assertEqual(len(calls), ANALYSIS_MAX_ATTEMPTS)
        self.assertEqual(loaded.status, "failed")
        self.assertEqual(loaded.analysis_attempts, ANALYSIS_MAX_ATTEMPTS)
        self.assertIn("Free quota exhausted", self._analysis(resume.id).error_message)
        self.assertEqual(len(self.sleeps), ANALYSIS_MAX_ATTEMPTS - 1)

    def test_processing_skips_resumes_that_are_not_waiting(self):
        analyzed = self._add_resume(resume_id="done", status="analyzed")

        def must_not_run(_text):
            raise AssertionError("should not analyze")

        process_resume_analysis(self.db, analyzed.id, analyze=must_not_run)
        process_resume_analysis(self.db, "deleted-resume", analyze=must_not_run)

        self.assertEqual(self._resume(analyzed.id).status, "analyzed")

    def test_queue_resets_attempts_and_validates_state(self):
        failed = self._add_resume(resume_id="failed", status="failed", attempts=3)
        busy = self._add_resume(resume_id="busy", status="analyzing")
        empty = self._add_resume(resume_id="empty", status="parsed", content_text="  ")

        queued = queue_resume_analysis(self.db, failed.id)
        self.assertEqual(queued.status, "queued")
        self.assertEqual(queued.analysis_attempts, 0)

        for resume_id, expected_status in [(busy.id, 409), (empty.id, 400), ("missing", 404)]:
            with self.assertRaises(HTTPException) as context:
                queue_resume_analysis(self.db, resume_id)
            self.assertEqual(context.exception.status_code, expected_status)

    def test_list_unfinished_returns_queued_and_interrupted_resumes(self):
        self._add_resume(resume_id="queued", status="queued")
        self._add_resume(resume_id="interrupted", status="analyzing")
        self._add_resume(resume_id="done", status="analyzed")
        self._add_resume(resume_id="manual", status="parsed")

        self.assertEqual(sorted(list_unfinished_resume_ids(self.db)), ["interrupted", "queued"])

    def test_analysis_reuses_successful_result_for_same_file_hash(self):
        existing_resume = self._add_resume(resume_id="resume-existing", status="analyzed", file_hash="same-hash")
        self.db.add(
            ResumeAnalysis(
                id="analysis-existing",
                resume_id=existing_resume.id,
                overall_score=86,
                result_json={"overallScore": 86, "summary": "可复用分析", "dimensions": [], "strengths": [], "suggestions": []},
                raw_ai_result='{"overallScore": 86}',
                usage_json={"total_tokens": 200},
            )
        )
        new_resume = self._add_resume(resume_id="resume-new", status="queued", file_hash="same-hash")

        def must_not_run(_text):
            raise AssertionError("should reuse the existing analysis")

        process_resume_analysis(self.db, new_resume.id, analyze=must_not_run)

        analysis = self._analysis(new_resume.id)
        self.assertEqual(self._resume(new_resume.id).status, "analyzed")
        self.assertEqual(analysis.overall_score, 86)
        self.assertEqual(analysis.result_json["summary"], "可复用分析")
        self.assertEqual(analysis.usage_json["total_tokens"], 200)

    def _add_resume(
        self,
        resume_id: str = "resume-1",
        status: str = "queued",
        attempts: int = 0,
        file_hash: str | None = None,
        content_text: str = "候选人有 Python 后端项目经验。",
    ) -> Resume:
        resume = Resume(
            id=resume_id,
            file_name=f"{resume_id}.pdf",
            file_path=f"storage/resumes/{resume_id}.pdf",
            file_size=123,
            file_hash=file_hash,
            content_text=content_text,
            status=status,
            analysis_attempts=attempts,
        )
        self.db.add(resume)
        self.db.commit()
        return resume

    def _resume(self, resume_id: str) -> Resume:
        self.db.expire_all()
        return self.db.query(Resume).filter(Resume.id == resume_id).one()

    def _analysis(self, resume_id: str) -> ResumeAnalysis:
        return self.db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).one()


if __name__ == "__main__":
    unittest.main()
