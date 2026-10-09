import unittest
from datetime import datetime, timezone
from io import BytesIO

from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.resume import report
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.report import build_resume_analysis_report_filename, build_resume_analysis_report_pdf


class ResumeReportExportTest(unittest.TestCase):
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
            id="resume-report",
            file_name="python-backend-resume.pdf",
            file_path="storage/resumes/python-backend-resume.pdf",
            file_size=1024,
            content_text="Candidate built FastAPI services and PostgreSQL integrations.",
            status="analyzed",
        )
        self.analysis = ResumeAnalysis(
            id="analysis-report",
            resume_id=self.resume.id,
            overall_score=86,
            created_at=datetime(2026, 7, 2, tzinfo=timezone.utc),
            result_json={
                "overallScore": 86,
                "summary": "Backend candidate with practical API and database experience.",
                "strengths": ["FastAPI project experience", "PostgreSQL data modeling"],
                "dimensions": [
                    {"name": "Project match", "score": 88, "comment": "Relevant backend work"},
                    {"name": "Technical depth", "score": 82, "comment": "Clear API/database foundation"},
                ],
                "suggestions": [
                    {
                        "priority": "High",
                        "type": "Content",
                        "title": "Add measurable outcomes",
                        "detail": "Include latency, throughput, or cost improvements for key projects.",
                    }
                ],
            },
        )
        self.db.add_all([self.resume, self.analysis])
        self.db.commit()

        def override_get_db():
            try:
                yield self.db
            finally:
                pass

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def test_downloads_analysis_report_as_pdf_attachment(self):
        response = self.client.get(f"/api/resumes/{self.resume.id}/analysis/report.pdf")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertIn("attachment", response.headers["content-disposition"])
        self.assertIn("python-backend-resume-", response.headers["content-disposition"])
        self.assertIn("filename*=UTF-8''python-backend-resume-20260702-", response.headers["content-disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertGreater(len(response.content), 500)

    def test_report_filename_uses_resume_name_and_analysis_date(self):
        self.resume.file_name = "王天宇个人简历 - 副本 (2).docx"

        filename = build_resume_analysis_report_filename(self.resume, self.analysis)

        self.assertEqual(filename, "王天宇个人简历-副本-2-20260702-简历分析报告.pdf")

    def test_builds_pdf_when_analysis_contains_chinese_text(self):
        self.resume.file_name = "王天宇个人简历.pdf"
        self.analysis.result_json = {
            "overallScore": 91,
            "summary": "候选人具备扎实的 Python 后端开发经验，项目描述完整。",
            "strengths": ["接口设计经验明确", "数据库建模能力较好"],
            "dimensions": [{"name": "岗位匹配度", "score": 90, "comment": "与后端岗位要求匹配"}],
            "suggestions": [
                {
                    "priority": "高优先级",
                    "type": "项目表达",
                    "title": "补充量化结果",
                    "detail": "建议补充接口响应时间、并发量或成本优化等可衡量指标。",
                }
            ],
        }

        pdf_bytes = build_resume_analysis_report_pdf(self.resume, self.analysis)

        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_bytes), 500)

    def test_pdf_styles_use_single_cjk_font_for_headings_and_body(self):
        report._FONT_NAME = "Helvetica"
        report._BOLD_FONT_NAME = "Helvetica-Bold"

        report._register_chinese_font()
        styles = report._build_styles()

        self.assertEqual(styles["title"].fontName, styles["body"].fontName)
        self.assertEqual(styles["section"].fontName, styles["body"].fontName)
        self.assertEqual(styles["cellStrong"].fontName, styles["cell"].fontName)

    def test_suggestion_title_and_detail_do_not_render_literal_br_tags(self):
        self.analysis.result_json = {
            "overallScore": 86,
            "summary": "候选人项目经验较完整。",
            "strengths": [],
            "dimensions": [],
            "suggestions": [
                {
                    "priority": "高优先级",
                    "type": "表达",
                    "title": "强化项目指标",
                    "detail": "补充 QPS、响应时间和稳定性数据。",
                }
            ],
        }

        pdf_bytes = build_resume_analysis_report_pdf(self.resume, self.analysis)
        extracted_text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()

        self.assertNotIn("<br/>", extracted_text)
        self.assertIn("强化项目指标", extracted_text)
        self.assertIn("补充 QPS", extracted_text)


if __name__ == "__main__":
    unittest.main()
