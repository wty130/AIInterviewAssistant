import hashlib
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.service import list_resumes, save_resume


class ResumeServiceTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()
        self.saved_paths: list[str] = []

    def tearDown(self):
        for relative_path in self.saved_paths:
            path = settings.project_root / relative_path
            if path.exists() and path.is_file():
                path.unlink()
        self.db.close()

    def test_save_resume_persists_hash_and_queues_analysis(self):
        content = "候选人有 Python 后端项目经验。".encode("utf-8")

        result = save_resume(self.db, "resume.txt", content)
        self.saved_paths.append(result.resume.file_path)

        loaded = self.db.query(Resume).filter(Resume.id == result.resume.id).first()

        self.assertFalse(result.duplicate)
        self.assertEqual(result.resume.status, "queued")
        self.assertEqual(loaded.file_hash, hashlib.sha256(content).hexdigest())
        self.assertIn("Python 后端", loaded.content_text)

    def test_uploading_same_content_returns_existing_resume(self):
        content = "同一份简历的内容。".encode("utf-8")
        first = save_resume(self.db, "first.txt", content)
        self.saved_paths.append(first.resume.file_path)

        second = save_resume(self.db, "renamed.txt", content)

        self.assertTrue(second.duplicate)
        self.assertEqual(second.resume.id, first.resume.id)
        self.assertEqual(second.resume.file_name, "first.txt")
        self.assertEqual(self.db.query(Resume).count(), 1)

    def test_gbk_text_resume_is_decoded(self):
        content = "张三，五年 Java 开发经验。".encode("gbk")

        result = save_resume(self.db, "resume.txt", content)
        self.saved_paths.append(result.resume.file_path)

        loaded = self.db.query(Resume).filter(Resume.id == result.resume.id).one()
        self.assertEqual(loaded.content_text, "张三，五年 Java 开发经验。")

    def test_upload_rejects_content_that_does_not_match_extension(self):
        with self.assertRaises(HTTPException) as context:
            save_resume(self.db, "resume.pdf", b"MZ\x90\x00 executable bytes")

        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("PDF", str(context.exception.detail))
        self.assertEqual(self.db.query(Resume).count(), 0)

    def test_upload_rejects_resume_without_extractable_text(self):
        storage_dir = settings.resume_storage_dir
        before = set(storage_dir.iterdir()) if storage_dir.exists() else set()

        with self.assertRaises(HTTPException) as context:
            save_resume(self.db, "empty.txt", b"   \n\n  ")

        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("没有从文件中提取到文字", str(context.exception.detail))
        self.assertEqual(self.db.query(Resume).count(), 0)
        # The stored file is removed again.
        self.assertEqual(set(storage_dir.iterdir()), before)

    def test_list_resumes_includes_latest_analysis_score(self):
        resume = Resume(
            id="resume-with-score",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            status="analyzed",
        )
        analysis = ResumeAnalysis(
            id="analysis-with-score",
            resume_id=resume.id,
            overall_score=88,
            result_json={"overallScore": 88},
        )
        self.db.add_all([resume, analysis])
        self.db.commit()

        resumes = list_resumes(self.db)

        self.assertEqual(resumes[0].overall_score, 88)

    def test_list_resumes_includes_error_of_failed_analysis(self):
        resume = Resume(
            id="resume-failed",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            status="failed",
            analysis_attempts=3,
        )
        self.db.add_all([resume, ResumeAnalysis(resume_id=resume.id, error_message="Free quota exhausted")])
        self.db.commit()

        listed = list_resumes(self.db)[0]

        self.assertEqual(listed.analysis_attempts, 3)
        self.assertEqual(listed.analysis_error, "Free quota exhausted")


if __name__ == "__main__":
    unittest.main()
