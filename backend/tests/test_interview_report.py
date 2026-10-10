import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.interview.models import InterviewAnswer, InterviewQuestion, InterviewSession
from app.modules.interview.reporting import process_interview_report
from app.modules.resume.models import Resume, ResumeAnalysis


def _evaluation(index, feedback):
    return {
        "questionIndex": index,
        "rubricScores": {"relevance": 85, "structure": 80, "technicalDepth": 78, "projectSpecificity": 82, "measurableOutcome": 70},
        "feedback": feedback,
        "strengths": ["职责边界清楚"],
        "weaknesses": ["缺少量化结果"],
        "referenceAnswer": "先讲背景，再讲方案和量化结果。",
        "keyPoints": ["背景", "方案", "结果"],
    }


class InterviewReportExportTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        self.db = TestingSessionLocal()

        self.resume = Resume(
            id="resume-interview-report",
            file_name="python-backend-resume.pdf",
            file_path="storage/resumes/python-backend-resume.pdf",
            file_size=1024,
            content_text="候选人具备 Python 后端项目经验。",
            status="analyzed",
        )
        self.analysis = ResumeAnalysis(
            id="analysis-interview-report",
            resume_id=self.resume.id,
            overall_score=86,
            result_json={"summary": "后端经验完整", "dimensions": []},
        )
        self.session = InterviewSession(
            id="session-report",
            resume_id=self.resume.id,
            target_role="Python 后端开发",
            difficulty="中等",
            question_count=2,
            status="finished",
            current_question_index=2,
            overall_score=85,
        )
        self.questions = [
            InterviewQuestion(
                id="question-1",
                session_id=self.session.id,
                question="请介绍一个后端项目。",
                category="项目深挖",
                difficulty="中等",
                reference_points_json=["项目背景", "量化结果"],
                sort_order=0,
            ),
            InterviewQuestion(
                id="question-2",
                session_id=self.session.id,
                question="请说明一次性能优化。",
                category="工程实践",
                difficulty="中等",
                reference_points_json=["定位过程", "优化方案"],
                sort_order=1,
            ),
        ]
        self.answers = [
            InterviewAnswer(
                session_id=self.session.id,
                question_id="question-1",
                answer_text="我负责接口设计和数据库建模。",
                score=82,
                feedback="项目背景清楚，但需要补充量化结果。",
                rubric_scores_json={
                    "relevance": 90,
                    "structure": 86,
                    "technicalDepth": 80,
                    "projectSpecificity": 84,
                    "measurableOutcome": 68,
                },
                strengths_json=["职责边界清楚"],
                weaknesses_json=["缺少量化结果"],
                follow_up_question="上线后带来了哪些指标变化？",
            ),
            InterviewAnswer(
                session_id=self.session.id,
                question_id="question-2",
                answer_text="我通过缓存降低了接口耗时。",
                score=88,
                feedback="优化路径清楚，可以补充压测方法。",
                rubric_scores_json={
                    "relevance": 92,
                    "structure": 88,
                    "technicalDepth": 84,
                    "projectSpecificity": 86,
                    "measurableOutcome": 78,
                },
                strengths_json=["优化路径清楚"],
                weaknesses_json=["压测方法不够具体"],
                follow_up_question="如何验证缓存没有引入一致性问题？",
            ),
        ]
        self.db.add_all([self.resume, self.analysis, self.session, *self.questions, *self.answers])
        self.db.commit()

        def override_get_db():
            try:
                yield self.db
            finally:
                pass

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

        # Reports are evaluated by the AI model in a background task; run it inline and offline here.
        def fake_ai_chat(_system_prompt, user_prompt):
            if '"evaluations"' in user_prompt:
                return {"evaluations": [_evaluation(0, "项目背景清楚，但需要补充量化结果。"), _evaluation(1, "优化路径清楚，可以补充压测方法。")]}
            return {"overallFeedback": "整体扎实", "strengths": ["优化路径清楚"], "weaknesses": ["压测方法不够具体"], "practiceTopics": ["验证方法"]}

        pdf_dir = tempfile.TemporaryDirectory()
        self.addCleanup(pdf_dir.cleanup)
        for target, replacement in (
            ("app.modules.interview.router.run_interview_report",
             lambda session_id: process_interview_report(self.db, session_id, ai_chat=fake_ai_chat)),
            ("app.modules.interview.reporting._report_pdf_path", lambda session_id: Path(pdf_dir.name) / f"{session_id}.pdf"),
        ):
            patcher = mock.patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _download_pdf(self):
        # The first report request queues the evaluation, which the patched task runs right away.
        self.assertEqual(self.client.get(f"/api/interviews/{self.session.id}/report").status_code, 200)
        return self.client.get(f"/api/interviews/{self.session.id}/report.pdf")

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def test_downloads_interview_report_as_pdf_attachment(self):
        response = self._download_pdf()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn("attachment", response.headers["content-disposition"])
        self.assertIn("filename*=UTF-8''Python-", response.headers["content-disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertGreater(len(response.content), 500)

    def test_interview_report_pdf_contains_answers_and_practice_topics(self):
        response = self._download_pdf()

        extracted_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)

        self.assertIn("面试复盘报告", extracted_text)
        self.assertIn("请介绍一个后端项目", extracted_text)
        self.assertIn("我负责接口设计和数据库建模", extracted_text)
        self.assertIn("项目背景清楚", extracted_text)
        self.assertIn("量化结果", extracted_text)
        self.assertNotIn("<br/>", extracted_text)

    def test_interview_report_pdf_handles_answers_longer_than_a_page(self):
        long_answer = "我负责订单服务的重构，先梳理调用链路，再拆分模块并补充监控。" * 200
        self.answers[0].answer_text = long_answer
        self.db.commit()

        response = self._download_pdf()

        self.assertEqual(response.status_code, 200)
        pages = PdfReader(BytesIO(response.content)).pages
        # The answer cell continues across pages instead of failing the layout.
        self.assertGreater(len(pages), 3)
        extracted_text = "\n".join(page.extract_text() for page in pages)
        self.assertIn("补充监控", extracted_text)
        self.assertIn("请说明一次性能优化", extracted_text)


if __name__ == "__main__":
    unittest.main()
