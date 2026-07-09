import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.modules.ai.prompts import RESUME_ANALYSIS_SYSTEM_PROMPT
from app.modules.resume.analyzer import trigger_resume_analysis, trigger_resume_analysis_stream
from app.modules.resume.models import Resume, ResumeAnalysis


class ResumeAnalyzerStreamTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()

    def tearDown(self):
        self.db.close()

    def test_stream_analysis_returns_error_when_ai_stream_is_empty(self):
        resume = Resume(
            id="resume-empty-stream",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            content_text="候选人有 Python 后端项目经验。",
            status="parsed",
        )
        self.db.add(resume)
        self.db.commit()

        with patch("app.modules.ai.client.analyze_resume_stream", return_value=iter([])):
            chunks = list(trigger_resume_analysis_stream(self.db, resume.id))

        self.assertTrue(chunks)
        self.assertIn("AI analysis returned no content", "".join(chunks))

        loaded_resume = self.db.query(Resume).filter(Resume.id == resume.id).first()
        analysis = self.db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume.id).first()

        self.assertEqual(loaded_resume.status, "failed")
        self.assertIsNotNone(analysis)
        self.assertIn("AI analysis returned no content", analysis.error_message)

    def test_stream_analysis_persists_token_usage(self):
        resume = Resume(
            id="resume-with-usage",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            content_text="候选人有 Python 后端项目经验。",
            status="parsed",
        )
        self.db.add(resume)
        self.db.commit()

        def fake_stream(_text, on_usage=None):
            if on_usage:
                on_usage({"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200})
            yield '{"overallScore": 80, "summary": "ok", "dimensions": [], "strengths": [], "suggestions": [], "interviewQuestions": []}'

        with patch("app.modules.ai.client.analyze_resume_stream", side_effect=fake_stream):
            chunks = list(trigger_resume_analysis_stream(self.db, resume.id))

        self.assertTrue(chunks)

        loaded_resume = self.db.query(Resume).filter(Resume.id == resume.id).first()
        analysis = self.db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume.id).first()

        self.assertEqual(loaded_resume.status, "analyzed")
        self.assertEqual(analysis.usage_json["prompt_tokens"], 120)
        self.assertEqual(analysis.usage_json["completion_tokens"], 80)
        self.assertEqual(analysis.usage_json["total_tokens"], 200)

    def test_resume_analysis_prompt_does_not_request_interview_questions(self):
        self.assertNotIn("interviewQuestions", RESUME_ANALYSIS_SYSTEM_PROMPT)
        self.assertIn("维度最多 4 个", RESUME_ANALYSIS_SYSTEM_PROMPT)
        self.assertIn("建议最多 4 条", RESUME_ANALYSIS_SYSTEM_PROMPT)

    def test_analysis_reuses_successful_result_for_same_file_hash(self):
        existing_resume = Resume(
            id="resume-existing",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            file_hash="same-hash",
            content_text="候选人有 Python 后端项目经验。",
            status="analyzed",
        )
        existing_analysis = ResumeAnalysis(
            id="analysis-existing",
            resume_id=existing_resume.id,
            overall_score=86,
            result_json={"overallScore": 86, "summary": "可复用分析", "dimensions": [], "strengths": [], "suggestions": []},
            raw_ai_result='{"overallScore": 86}',
            usage_json={"total_tokens": 200},
        )
        new_resume = Resume(
            id="resume-new",
            file_name="resume-copy.pdf",
            file_path="storage/resumes/resume-copy.pdf",
            file_size=123,
            file_hash="same-hash",
            content_text="候选人有 Python 后端项目经验。",
            status="parsed",
        )
        self.db.add_all([existing_resume, existing_analysis, new_resume])
        self.db.commit()

        with patch("app.modules.resume.analyzer.analyze_resume_text") as analyze_resume_text:
            analysis = trigger_resume_analysis(self.db, new_resume.id)

        analyze_resume_text.assert_not_called()
        self.assertEqual(analysis["overall_score"], 86)

        loaded_resume = self.db.query(Resume).filter(Resume.id == new_resume.id).first()
        loaded_analysis = self.db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == new_resume.id).first()

        self.assertEqual(loaded_resume.status, "analyzed")
        self.assertEqual(loaded_analysis.result_json["summary"], "可复用分析")
        self.assertEqual(loaded_analysis.usage_json["total_tokens"], 200)


if __name__ == "__main__":
    unittest.main()
