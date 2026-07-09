import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.interview.models import InterviewAnswer, InterviewReport, InterviewSession
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate, InterviewQuestionCreate
from app.modules.interview.service import (
    _build_resume_context_for_interview,
    add_interview_questions,
    create_interview_session,
    evaluate_interview_answer,
    generate_interview_questions,
    get_interview_messages,
    get_interview_report,
    get_interview_session,
    list_interview_sessions,
    submit_interview_answer,
)
from app.modules.ai.interview_prompts import (
    build_answer_evaluation_prompt,
    build_interview_questions_prompt,
)


class InterviewServiceTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()

    def tearDown(self):
        self.db.close()

    def test_create_session_from_analyzed_resume(self):
        resume = Resume(
            id="resume-1",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            content_text="候选人有 FastAPI 和 PostgreSQL 项目经验。",
            status="analyzed",
        )
        analysis = ResumeAnalysis(
            id="analysis-1",
            resume_id=resume.id,
            overall_score=82,
            result_json={"summary": "项目经验完整", "dimensions": []},
        )
        self.db.add_all([resume, analysis])
        self.db.commit()

        session = create_interview_session(
            self.db,
            InterviewCreate(
                resume_id=resume.id,
                target_role="Python 后端开发",
                difficulty="中等",
                question_count=3,
            ),
        )

        self.assertEqual(session.resume_id, resume.id)
        self.assertEqual(session.target_role, "Python 后端开发")
        self.assertEqual(session.difficulty, "中等")
        self.assertEqual(session.status, "created")
        self.assertEqual(session.current_question_index, 0)

        loaded = get_interview_session(self.db, session.id)
        self.assertEqual(loaded.id, session.id)
        self.assertEqual(loaded.resume_id, resume.id)

    def test_create_session_rejects_unanalyzed_resume(self):
        resume = Resume(
            id="resume-2",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            status="parsed",
        )
        self.db.add(resume)
        self.db.commit()

        with self.assertRaises(HTTPException) as context:
            create_interview_session(
                self.db,
                InterviewCreate(
                    resume_id=resume.id,
                    target_role="Python 后端开发",
                    difficulty="中等",
                    question_count=3,
                ),
            )

        self.assertEqual(context.exception.status_code, 400)

    def test_add_questions_and_submit_answer(self):
        session = self._create_analyzed_session()

        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍你最有代表性的 FastAPI 项目。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["项目背景", "技术选型", "量化结果"],
                    sort_order=0,
                )
            ],
        )

        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0].session_id, session.id)
        self.assertEqual(questions[0].sort_order, 0)

        answer = submit_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(
                question_id=questions[0].id,
                answer_text="我负责过一个基于 FastAPI 的简历分析系统。",
            ),
        )

        self.assertEqual(answer.session_id, session.id)
        self.assertEqual(answer.question_id, questions[0].id)
        self.assertEqual(answer.score, None)

        messages = get_interview_messages(self.db, session.id)
        self.assertEqual(len(messages["questions"]), 1)
        self.assertEqual(len(messages["answers"]), 1)

    def test_question_prompt_includes_context_and_json_shape(self):
        prompt = build_interview_questions_prompt(
            resume_text="候选人做过 FastAPI 项目。",
            analysis_json={"summary": "项目经验完整"},
            target_role="Python 后端开发",
            difficulty="中等",
            question_count=3,
            existing_questions=["请介绍你的项目。"],
        )

        self.assertIn("Python 后端开发", prompt)
        self.assertIn("中等", prompt)
        self.assertIn("项目经验完整", prompt)
        self.assertIn("questions", prompt)
        self.assertIn("referencePoints", prompt)

    def test_question_prompt_uses_resume_summary_instead_of_full_resume_text(self):
        long_resume = "候选人有 FastAPI 项目经验。" + "这是一段很长的简历正文。" * 80
        analysis_json = {"summary": "候选人具备后端项目经验", "dimensions": []}

        resume_context = _build_resume_context_for_interview(long_resume, analysis_json)
        prompt = build_interview_questions_prompt(
            resume_text=resume_context,
            analysis_json=analysis_json,
            target_role="Python 后端开发",
            difficulty="中等",
            question_count=3,
            existing_questions=[],
        )

        self.assertIn("候选人具备后端项目经验", prompt)
        self.assertNotIn("这是一段很长的简历正文。这是一段很长的简历正文。这是一段很长的简历正文。", prompt)

    def test_answer_prompt_includes_question_answer_and_json_shape(self):
        prompt = build_answer_evaluation_prompt(
            question="请介绍你的 FastAPI 项目。",
            answer_text="我负责接口设计和数据库建模。",
            reference_points=["接口设计", "数据库建模"],
        )

        self.assertIn("请介绍你的 FastAPI 项目", prompt)
        self.assertIn("我负责接口设计", prompt)
        self.assertIn("score", prompt)
        self.assertIn("followUpQuestion", prompt)

    def test_answer_prompt_requires_rubric_scores(self):
        prompt = build_answer_evaluation_prompt(
            question="请介绍你的 FastAPI 项目。",
            answer_text="我负责接口设计。",
            reference_points=["接口设计", "量化结果"],
        )

        self.assertIn("rubricScores", prompt)
        self.assertIn("relevance", prompt)
        self.assertIn("measurableOutcome", prompt)

    def test_generate_questions_with_ai_callable_persists_questions(self):
        session = self._create_analyzed_session()

        def fake_ai_chat(_system_prompt, _user_prompt):
            return {
                "questions": [
                    {
                        "question": "请介绍你在 FastAPI 项目中的职责。",
                        "category": "项目深挖",
                        "difficulty": "中等",
                        "referencePoints": ["职责边界", "技术选型"],
                    },
                    {
                        "question": "你如何设计 PostgreSQL 表结构？",
                        "category": "数据库",
                        "difficulty": "中等",
                        "referencePoints": ["表结构", "索引"],
                    },
                ]
            }

        questions = generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0].sort_order, 0)
        self.assertEqual(questions[1].sort_order, 1)
        self.assertEqual(questions[0].reference_points_json, ["职责边界", "技术选型"])

    def test_generate_questions_falls_back_in_development_when_ai_fails(self):
        session = self._create_analyzed_session()
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(_system_prompt, _user_prompt):
            raise RuntimeError("Arrearage")

        questions = generate_interview_questions(self.db, session.id, ai_chat=failing_ai_chat)

        self.assertEqual(len(questions), 3)
        self.assertEqual(questions[0].sort_order, 0)
        self.assertIn("Python 后端开发", questions[0].question)
        self.assertGreaterEqual(len(questions[0].reference_points_json), 2)

    def test_evaluate_answer_with_ai_callable_persists_feedback(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍你在 FastAPI 项目中的职责。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["职责边界", "技术选型"],
                    sort_order=0,
                )
            ],
        )

        def fake_ai_chat(_system_prompt, _user_prompt):
            return {
                "score": 78,
                "feedback": "回答覆盖了职责，但缺少量化结果。",
                "strengths": ["职责说明清楚"],
                "weaknesses": ["缺少指标"],
                "followUpQuestion": "你如何衡量这个项目的效果？",
            }

        answer = evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(
                question_id=questions[0].id,
                answer_text="我负责接口设计和数据库建模。",
            ),
            ai_chat=fake_ai_chat,
        )

        self.assertEqual(answer.score, 78)
        self.assertEqual(answer.feedback, "回答覆盖了职责，但缺少量化结果。")
        self.assertEqual(answer.strengths_json, ["职责说明清楚"])
        self.assertEqual(answer.weaknesses_json, ["缺少指标"])
        self.assertEqual(answer.follow_up_question, "你如何衡量这个项目的效果？")

    def test_evaluate_answer_persists_rubric_scores(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍你在 FastAPI 项目中的职责。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["职责边界", "技术选型", "量化结果"],
                    sort_order=0,
                )
            ],
        )

        def fake_ai_chat(_system_prompt, _user_prompt):
            return {
                "score": 81,
                "feedback": "回答覆盖了职责和技术选型，但量化结果不足。",
                "rubricScores": {
                    "relevance": 88,
                    "structure": 78,
                    "technicalDepth": 82,
                    "projectSpecificity": 86,
                    "measurableOutcome": 70,
                },
                "strengths": ["能说明个人职责", "能解释技术选型"],
                "weaknesses": ["缺少量化指标"],
                "followUpQuestion": "这个项目上线后带来了哪些可量化收益？",
            }

        answer = evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(
                question_id=questions[0].id,
                answer_text="我负责接口设计和数据库建模，并参与 FastAPI 服务拆分。",
            ),
            ai_chat=fake_ai_chat,
        )

        self.assertEqual(answer.rubric_scores_json["relevance"], 88)
        self.assertEqual(answer.rubric_scores_json["measurableOutcome"], 70)

    def test_evaluate_last_generated_question_finishes_session_with_average_score(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍一个后端项目。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["项目背景"],
                    sort_order=0,
                ),
                InterviewQuestionCreate(
                    question="请说明一次性能优化。",
                    category="工程实践",
                    difficulty="中等",
                    reference_points_json=["量化结果"],
                    sort_order=1,
                ),
            ],
        )
        scores = [80, 90]

        def fake_ai_chat(_system_prompt, _user_prompt):
            return {
                "score": scores.pop(0),
                "feedback": "回答有效。",
                "rubricScores": {
                    "relevance": 80,
                    "structure": 80,
                    "technicalDepth": 80,
                    "projectSpecificity": 80,
                    "measurableOutcome": 80,
                },
                "strengths": [],
                "weaknesses": [],
                "followUpQuestion": None,
            }

        evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(question_id=questions[0].id, answer_text="第一个回答"),
            ai_chat=fake_ai_chat,
        )
        midway = get_interview_session(self.db, session.id)
        self.assertEqual(midway.status, "answering")
        self.assertEqual(midway.overall_score, None)

        evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(question_id=questions[1].id, answer_text="第二个回答"),
            ai_chat=fake_ai_chat,
        )
        finished = get_interview_session(self.db, session.id)

        self.assertEqual(finished.status, "finished")
        self.assertEqual(finished.overall_score, 85)
        self.assertEqual(finished.current_question_index, 2)

    def test_list_sessions_repairs_stale_finished_session_progress(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍你的项目职责。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["职责边界"],
                    sort_order=0,
                ),
                InterviewQuestionCreate(
                    question="请说明一次性能优化。",
                    category="工程实践",
                    difficulty="中等",
                    reference_points_json=["量化结果"],
                    sort_order=1,
                ),
            ],
        )
        stale_session = self.db.query(InterviewSession).filter(InterviewSession.id == session.id).one()
        stale_session.status = "answering"
        stale_session.current_question_index = 2
        stale_session.overall_score = None
        self.db.add_all(
            [
                InterviewAnswer(
                    session_id=session.id,
                    question_id=questions[0].id,
                    answer_text="第一个回答",
                    score=80,
                ),
                InterviewAnswer(
                    session_id=session.id,
                    question_id=questions[1].id,
                    answer_text="第二个回答",
                    score=90,
                ),
            ]
        )
        self.db.commit()

        sessions = list_interview_sessions(self.db)
        repaired = next(item for item in sessions if item.id == session.id)

        self.assertEqual(repaired.status, "finished")
        self.assertEqual(repaired.overall_score, 85)
        persisted = self.db.query(InterviewSession).filter(InterviewSession.id == session.id).one()
        self.assertEqual(persisted.status, "finished")
        self.assertEqual(persisted.overall_score, 85)

    def test_get_interview_report_persists_completed_session_summary(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍一个后端项目。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["项目背景", "个人职责", "量化结果"],
                    sort_order=0,
                ),
                InterviewQuestionCreate(
                    question="请说明一次性能优化。",
                    category="工程实践",
                    difficulty="中等",
                    reference_points_json=["定位过程", "优化方案", "量化结果"],
                    sort_order=1,
                ),
            ],
        )
        self.db.add_all(
            [
                InterviewAnswer(
                    session_id=session.id,
                    question_id=questions[0].id,
                    answer_text="我负责接口设计和数据库建模。",
                    score=78,
                    feedback="项目背景清楚，但缺少量化结果。",
                    rubric_scores_json={
                        "relevance": 86,
                        "structure": 80,
                        "technicalDepth": 76,
                        "projectSpecificity": 82,
                        "measurableOutcome": 58,
                    },
                    strengths_json=["职责边界清楚"],
                    weaknesses_json=["缺少量化结果"],
                    follow_up_question="上线后带来了哪些指标变化？",
                ),
                InterviewAnswer(
                    session_id=session.id,
                    question_id=questions[1].id,
                    answer_text="我通过缓存降低了接口耗时。",
                    score=88,
                    feedback="优化路径清楚，可以补充压测方法。",
                    rubric_scores_json={
                        "relevance": 90,
                        "structure": 84,
                        "technicalDepth": 86,
                        "projectSpecificity": 88,
                        "measurableOutcome": 80,
                    },
                    strengths_json=["优化路径清楚"],
                    weaknesses_json=["压测方法不够具体"],
                    follow_up_question="如何验证缓存没有引入一致性问题？",
                ),
            ]
        )
        self.db.commit()

        report = get_interview_report(self.db, session.id)

        self.assertEqual(report.session_id, session.id)
        self.assertEqual(report.overall_score, 83)
        self.assertEqual(report.answered_count, 2)
        self.assertEqual(report.question_count, 2)
        self.assertEqual(report.rubric_averages["measurableOutcome"], 69)
        self.assertIn("缺少量化结果", report.weaknesses)
        self.assertIn("量化结果", report.practice_topics)
        self.assertEqual(len(report.question_reviews), 2)
        self.assertEqual(report.question_reviews[0].answer_text, "我负责接口设计和数据库建模。")

        persisted = self.db.query(InterviewReport).filter(InterviewReport.session_id == session.id).one()
        self.assertEqual(persisted.overall_score, 83)
        self.assertEqual(persisted.report_json["questionReviews"][0]["answerText"], "我负责接口设计和数据库建模。")
        self.assertEqual(persisted.report_json["rubricAverages"]["measurableOutcome"], 69)

        reused = get_interview_report(self.db, session.id)
        self.assertEqual(reused.id, persisted.id)

    def test_evaluate_answer_falls_back_in_development_when_ai_fails(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(
                    question="请介绍你在 FastAPI 项目中的职责。",
                    category="项目深挖",
                    difficulty="中等",
                    reference_points_json=["职责边界", "技术选型"],
                    sort_order=0,
                )
            ],
        )
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(_system_prompt, _user_prompt):
            raise RuntimeError("Arrearage")

        answer = evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(
                question_id=questions[0].id,
                answer_text="我负责接口设计和数据库建模。",
            ),
            ai_chat=failing_ai_chat,
        )

        self.assertIsNotNone(answer.score)
        self.assertIn("本地开发降级", answer.feedback)
        self.assertIsNotNone(answer.rubric_scores_json)
        self.assertIn("relevance", answer.rubric_scores_json)
        self.assertIn("technicalDepth", answer.rubric_scores_json)
        self.assertGreaterEqual(len(answer.strengths_json), 1)
        self.assertGreaterEqual(len(answer.weaknesses_json), 1)
        self.assertIsNotNone(answer.follow_up_question)

    def test_app_registers_interview_routes(self):
        from app.main import app

        paths = {route.path for route in app.routes}

        self.assertIn("/api/interviews", paths)
        self.assertIn("/api/interviews/{session_id}", paths)
        self.assertIn("/api/interviews/{session_id}/questions", paths)
        self.assertIn("/api/interviews/{session_id}/questions/generate", paths)
        self.assertIn("/api/interviews/{session_id}/answers", paths)
        self.assertIn("/api/interviews/{session_id}/answers/evaluate", paths)
        self.assertIn("/api/interviews/{session_id}/messages", paths)
        self.assertIn("/api/interviews/{session_id}/finish", paths)
        self.assertIn("/api/interviews/{session_id}/report", paths)

    def _create_analyzed_session(self):
        resume = Resume(
            id="resume-for-session",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            content_text="候选人有 FastAPI 和 PostgreSQL 项目经验。",
            status="analyzed",
        )
        analysis = ResumeAnalysis(
            id="analysis-for-session",
            resume_id=resume.id,
            overall_score=82,
            result_json={"summary": "项目经验完整", "dimensions": []},
        )
        self.db.add_all([resume, analysis])
        self.db.commit()
        return create_interview_session(
            self.db,
            InterviewCreate(
                resume_id=resume.id,
                target_role="Python 后端开发",
                difficulty="中等",
                question_count=3,
            ),
        )


if __name__ == "__main__":
    unittest.main()
