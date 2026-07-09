import asyncio
import hashlib
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.core.config import settings
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.resume.service import list_resumes, save_resume


class FakeUploadFile:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self) -> bytes:
        return self._content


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

    def test_save_resume_persists_sha256_file_hash(self):
        content = "候选人有 Python 后端项目经验。".encode("utf-8")

        resume = asyncio.run(save_resume(self.db, FakeUploadFile("resume.txt", content)))
        self.saved_paths.append(resume.file_path)

        loaded = self.db.query(Resume).filter(Resume.id == resume.id).first()

        self.assertEqual(loaded.file_hash, hashlib.sha256(content).hexdigest())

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


if __name__ == "__main__":
    unittest.main()
