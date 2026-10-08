import unittest
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.knowledge.models import DocumentChunk, KnowledgeBase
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
        self.assertIn("rubricScores", prompt)
        self.assertIn("不需要输出总分", prompt)
        self.assertIn("评分标尺", prompt)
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
            # Every dimension gets the same score, so the weighted total equals it.
            score = scores.pop(0)
            return {
                "feedback": "回答有效。",
                "rubricScores": {
                    "relevance": score,
                    "structure": score,
                    "technicalDepth": score,
                    "projectSpecificity": score,
                    "measurableOutcome": score,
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

        def unavailable_ai(_system_prompt, _user_prompt):
            raise RuntimeError("AI down")

        with self.assertLogs("app.modules.interview.service", level="ERROR"):
            report = get_interview_report(self.db, session.id, ai_chat=unavailable_ai)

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

        def must_not_be_called(_system_prompt, _user_prompt):
            raise AssertionError("cached report should be reused")

        reused = get_interview_report(self.db, session.id, ai_chat=must_not_be_called)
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

    def test_create_session_from_knowledge_bases(self):
        redis_base = self._create_knowledge_base("Redis 笔记", ["Redis 缓存穿透可以用布隆过滤器和缓存空值解决。"])
        mysql_base = self._create_knowledge_base("MySQL 索引", ["B+Tree 的叶子节点通过链表连接，适合范围查询。"])

        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[redis_base.id, mysql_base.id], question_count=3),
        )

        self.assertIsNone(session.resume_id)
        self.assertEqual(session.knowledge_base_ids, [redis_base.id, mysql_base.id])
        self.assertEqual(session.source_title, "Redis 笔记、MySQL 索引")
        self.assertEqual(session.status, "created")
        self.assertEqual(list_interview_sessions(self.db)[0].source_title, "Redis 笔记、MySQL 索引")

    def test_knowledge_source_title_summarizes_many_bases(self):
        bases = [self._create_knowledge_base(f"资料{index}", [f"第 {index} 份资料的知识点内容足够长。"]) for index in range(5)]

        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[base.id for base in bases]),
        )

        self.assertEqual(session.source_title, "资料0、资料1、资料2 等 5 个知识库")

    def test_create_session_requires_exactly_one_source(self):
        with self.assertRaises(ValidationError):
            InterviewCreate()
        with self.assertRaises(ValidationError):
            InterviewCreate(resume_id="resume-1", knowledge_base_ids=["kb-1"])

    def test_create_session_rejects_missing_or_unprocessed_knowledge_bases(self):
        ready = self._create_knowledge_base("已就绪", ["Redis 是内存数据库，支持多种数据结构。"])
        processing = self._create_knowledge_base("处理中", [], status="parsing")

        with self.assertRaises(HTTPException) as missing:
            create_interview_session(self.db, InterviewCreate(knowledge_base_ids=[ready.id, "missing"]))
        self.assertEqual(missing.exception.status_code, 404)

        with self.assertRaises(HTTPException) as not_ready:
            create_interview_session(self.db, InterviewCreate(knowledge_base_ids=[ready.id, processing.id]))
        self.assertEqual(not_ready.exception.status_code, 400)
        self.assertIn("处理中", str(not_ready.exception.detail))

    def test_generate_questions_from_knowledge_bases_uses_excerpts_from_each_base(self):
        redis_base = self._create_knowledge_base(
            "Redis 笔记",
            [f"Redis 知识点 {index}：缓存穿透可以用布隆过滤器和缓存空值来解决。" for index in range(10)],
        )
        mysql_base = self._create_knowledge_base(
            "MySQL 索引",
            ["MySQL 的 B+Tree 叶子节点通过链表连接，适合范围查询。"],
        )
        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[redis_base.id, mysql_base.id], question_count=2, target_role="后端开发"),
        )
        prompts: list[str] = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {
                "questions": [
                    {"question": "缓存穿透如何解决？", "category": "Redis 缓存", "referencePoints": ["布隆过滤器", "缓存空值"]},
                    {"question": "为什么 B+Tree 适合范围查询？", "referencePoints": ["叶子节点链表"]},
                    {"question": "多出来的题会被截断", "referencePoints": []},
                ]
            }

        questions = generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertEqual(len(prompts), 1)
        self.assertIn("来源：Redis 笔记", prompts[0])
        # The small knowledge base still gets a slot even though the other one has many chunks.
        self.assertIn("来源：MySQL 索引", prompts[0])
        self.assertIn("后端开发", prompts[0])
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0].category, "Redis 缓存")
        self.assertEqual(questions[1].category, "知识点")
        self.assertEqual(questions[0].reference_points_json, ["布隆过滤器", "缓存空值"])
        self.assertEqual(get_interview_session(self.db, session.id).status, "questioning")

    def test_generate_knowledge_questions_falls_back_in_development_when_ai_fails(self):
        knowledge_base = self._create_knowledge_base(
            "Redis 笔记",
            [
                "缓存穿透指查询不存在的数据。可以用布隆过滤器拦截。也可以缓存空值。",
                "缓存雪崩指大量 key 在同一时间集中过期。可以给过期时间加随机值，或者做多级缓存。",
            ],
            questions=["什么是缓存穿透？", None],
        )
        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[knowledge_base.id], question_count=2),
        )
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(_system_prompt, _user_prompt):
            raise RuntimeError("Arrearage")

        questions = generate_interview_questions(self.db, session.id, ai_chat=failing_ai_chat)

        self.assertEqual(len(questions), 2)
        self.assertTrue(any("什么是缓存穿透？" in question.question for question in questions))
        self.assertTrue(all(question.reference_points_json for question in questions))

    def test_generate_knowledge_questions_requires_usable_content(self):
        knowledge_base = self._create_knowledge_base("空资料", ["太短"])
        session = create_interview_session(self.db, InterviewCreate(knowledge_base_ids=[knowledge_base.id]))

        with self.assertRaises(HTTPException) as context:
            generate_interview_questions(self.db, session.id, ai_chat=lambda *_args: {"questions": []})

        self.assertEqual(context.exception.status_code, 400)

    def test_generate_questions_inserts_follow_ups_after_their_main_question(self):
        knowledge_base = self._create_knowledge_base(
            "Redis 笔记",
            ["Redis 分布式锁释放时要用 Lua 脚本保证比较和删除的原子性，避免误删别人的锁。"],
        )
        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[knowledge_base.id], question_count=2, follow_up_count=1),
        )
        prompts: list[str] = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {
                "questions": [
                    {
                        "question": "分布式锁为什么会误删？",
                        "category": "Redis 锁",
                        "referencePoints": ["非原子"],
                        "followUps": [
                            {"question": "Lua 脚本为什么能保证原子性？", "referencePoints": ["单线程执行"]},
                            {"question": "多出来的追问会被截断", "referencePoints": []},
                        ],
                    },
                    {
                        "question": "锁过期了业务还没执行完怎么办？",
                        "followUps": ["看门狗续期是怎么实现的？"],
                    },
                ]
            }

        questions = generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertIn("恰好 1 个追问", prompts[0])
        self.assertEqual(
            [question.question for question in questions],
            [
                "分布式锁为什么会误删？",
                "Lua 脚本为什么能保证原子性？",
                "锁过期了业务还没执行完怎么办？",
                "看门狗续期是怎么实现的？",
            ],
        )
        self.assertEqual([question.sort_order for question in questions], [0, 1, 2, 3])
        self.assertEqual([question.is_follow_up for question in questions], [False, True, False, True])
        self.assertEqual(questions[1].parent_question_id, questions[0].id)
        self.assertEqual(questions[3].parent_question_id, questions[2].id)
        self.assertEqual(questions[1].category, "Redis 锁 · 追问")
        self.assertEqual(questions[1].reference_points_json, ["单线程执行"])
        self.assertEqual(questions[3].reference_points_json, [])

    def test_generate_questions_without_follow_ups_ignores_returned_follow_ups(self):
        session = self._create_analyzed_session()

        def fake_ai_chat(_system_prompt, user_prompt):
            self.assertIn("不需要追问", user_prompt)
            return {"questions": [{"question": "介绍一个项目。", "followUps": ["追问一"]}]}

        questions = generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertEqual(len(questions), 1)
        self.assertFalse(questions[0].is_follow_up)

    def test_local_fallback_generates_follow_ups(self):
        resume = Resume(
            id="resume-follow-up",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=123,
            content_text="候选人有 FastAPI 项目经验。",
            status="analyzed",
        )
        self.db.add_all([
            resume,
            ResumeAnalysis(id="analysis-follow-up", resume_id=resume.id, overall_score=80, result_json={"summary": "经验完整"}),
        ])
        self.db.commit()
        session = create_interview_session(
            self.db,
            InterviewCreate(resume_id=resume.id, question_count=2, follow_up_count=2),
        )
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(_system_prompt, _user_prompt):
            raise RuntimeError("Arrearage")

        questions = generate_interview_questions(self.db, session.id, ai_chat=failing_ai_chat)

        self.assertEqual(len(questions), 6)
        self.assertEqual([question.is_follow_up for question in questions], [False, True, True, False, True, True])
        self.assertEqual([question.sort_order for question in questions], list(range(6)))
        self.assertEqual(questions[2].parent_question_id, questions[0].id)

    def test_session_finishes_only_after_follow_ups_are_answered(self):
        knowledge_base = self._create_knowledge_base("Redis 笔记", ["Redis 是内存数据库，读写速度快，单线程配合 IO 多路复用，适合做缓存和计数器。"])
        session = create_interview_session(
            self.db,
            InterviewCreate(knowledge_base_ids=[knowledge_base.id], question_count=1, follow_up_count=1),
        )
        generate_interview_questions(
            self.db,
            session.id,
            ai_chat=lambda *_args: {"questions": [{"question": "Redis 为什么快？", "followUps": ["单线程为什么不慢？"]}]},
        )

        def fake_evaluation(_system_prompt, _user_prompt):
            return {"score": 80, "feedback": "不错", "rubricScores": {}, "strengths": [], "weaknesses": []}

        detail = get_interview_session(self.db, session.id)
        self.assertEqual(detail.follow_up_count, 1)
        evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=detail.questions[0].id, answer_text="内存操作"), ai_chat=fake_evaluation
        )
        self.assertEqual(get_interview_session(self.db, session.id).status, "answering")

        evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=detail.questions[1].id, answer_text="IO 多路复用"), ai_chat=fake_evaluation
        )
        finished = get_interview_session(self.db, session.id)
        report = get_interview_report(
            self.db,
            session.id,
            ai_chat=lambda *_args: {"strengths": ["回答准确"], "weaknesses": ["缺少原理"], "practiceTopics": ["Redis 原理"]},
        )

        self.assertEqual(finished.status, "finished")
        self.assertEqual(report.question_count, 2)
        self.assertEqual([review.is_follow_up for review in report.question_reviews], [False, True])

    def test_create_session_validates_question_and_follow_up_counts(self):
        with self.assertRaises(ValidationError):
            InterviewCreate(knowledge_base_ids=["kb"], question_count=21)
        with self.assertRaises(ValidationError):
            InterviewCreate(knowledge_base_ids=["kb"], follow_up_count=4)
        self.assertEqual(InterviewCreate(knowledge_base_ids=["kb"], question_count=12).question_count, 12)

    def test_evaluate_answer_uses_weighted_dimension_score_instead_of_model_total(self):
        session = self._create_analyzed_session()
        question = add_interview_questions(
            self.db,
            session.id,
            [InterviewQuestionCreate(question="介绍一个项目。", sort_order=0)],
        )[0]

        def fake_ai_chat(_system_prompt, _user_prompt):
            return {
                "score": 92,
                "feedback": "还行",
                "rubricScores": {
                    "relevance": 90,
                    "structure": 80,
                    "technicalDepth": 70,
                    "projectSpecificity": 60,
                    "measurableOutcome": 50,
                },
            }

        answer = evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=question.id, answer_text="回答"), ai_chat=fake_ai_chat
        )

        # 90*.25 + 80*.15 + 70*.25 + 60*.20 + 50*.15 = 71.5
        self.assertEqual(answer.score, 72)

    def test_knowledge_interview_is_scored_with_knowledge_rubric(self):
        knowledge_base = self._create_knowledge_base("Redis 笔记", ["Redis 是内存数据库，单线程配合 IO 多路复用，读写非常快。"])
        session = create_interview_session(self.db, InterviewCreate(knowledge_base_ids=[knowledge_base.id]))
        question = add_interview_questions(
            self.db,
            session.id,
            [InterviewQuestionCreate(question="Redis 为什么快？", sort_order=0)],
        )[0]
        prompts: list[str] = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {
                "feedback": "准确",
                "rubricScores": {
                    "relevance": 90,
                    "accuracy": 80,
                    "principle_depth": 70,
                    "technicalDepth": 60,
                    "structure": 50,
                },
            }

        answer = evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=question.id, answer_text="内存操作"), ai_chat=fake_ai_chat
        )

        self.assertIn("accuracy（准确性）", prompts[0])
        self.assertIn("principleDepth（原理深度）", prompts[0])
        self.assertNotIn("projectSpecificity", prompts[0])
        self.assertEqual(answer.rubric_scores_json["principleDepth"], 70)
        # 90*.20 + 80*.30 + 70*.20 + 60*.15 + 50*.15 = 72.5
        self.assertEqual(answer.score, 72)

    def test_knowledge_interview_local_fallback_uses_knowledge_rubric(self):
        knowledge_base = self._create_knowledge_base("Redis 笔记", ["Redis 是内存数据库，单线程配合 IO 多路复用，读写非常快。"])
        session = create_interview_session(self.db, InterviewCreate(knowledge_base_ids=[knowledge_base.id]))
        question = add_interview_questions(
            self.db,
            session.id,
            [InterviewQuestionCreate(question="Redis 为什么快？", reference_points_json=["内存", "多路复用"], sort_order=0)],
        )[0]
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(_system_prompt, _user_prompt):
            raise RuntimeError("down")

        answer = evaluate_interview_answer(
            self.db,
            session.id,
            InterviewAnswerCreate(question_id=question.id, answer_text="因为是内存操作，并且用了 IO 多路复用。"),
            ai_chat=failing_ai_chat,
        )

        self.assertEqual(
            set(answer.rubric_scores_json), {"relevance", "accuracy", "principleDepth", "technicalDepth", "structure"}
        )
        self.assertIsNotNone(answer.score)

    def test_report_uses_ai_summary_and_rebuilds_reports_from_older_versions(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [
                InterviewQuestionCreate(question=f"第 {index} 题", sort_order=index)
                for index in range(3)
            ],
        )
        for question in questions:
            self.db.add(
                InterviewAnswer(
                    session_id=session.id,
                    question_id=question.id,
                    answer_text="回答",
                    score=80,
                    strengths_json=[f"{question.question}优点A", f"{question.question}优点B"],
                    weaknesses_json=[f"{question.question}不足A", f"{question.question}不足B"],
                )
            )
        # A report cached by the previous format: every point from every question, no version.
        self.db.add(
            InterviewReport(
                session_id=session.id,
                overall_score=80,
                report_json={"overallScore": 80, "strengths": ["旧"] * 6, "weaknesses": ["旧"] * 6},
            )
        )
        self.db.commit()
        prompts: list[str] = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {
                "strengths": ["表达清晰", "表达清晰", "覆盖全面"],
                "weaknesses": ["缺少原理"],
                "practiceTopics": ["底层原理", "边界条件"],
            }

        report = get_interview_report(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertEqual(len(prompts), 1)
        self.assertIn("第 0 题优点A", prompts[0])
        self.assertEqual(report.strengths, ["表达清晰", "覆盖全面"])
        self.assertEqual(report.weaknesses, ["缺少原理"])
        self.assertEqual(report.practice_topics, ["底层原理", "边界条件"])
        # Per-question detail is still available in the reviews.
        self.assertEqual(report.question_reviews[0].strengths, ["第 0 题优点A", "第 0 题优点B"])
        self.assertEqual(self.db.query(InterviewReport).filter(InterviewReport.session_id == session.id).count(), 1)

    def test_report_fallback_summary_takes_first_point_per_question(self):
        session = self._create_analyzed_session()
        questions = add_interview_questions(
            self.db,
            session.id,
            [InterviewQuestionCreate(question=f"第 {index} 题", sort_order=index) for index in range(7)],
        )
        for question in questions:
            self.db.add(
                InterviewAnswer(
                    session_id=session.id,
                    question_id=question.id,
                    answer_text="回答",
                    score=80,
                    strengths_json=[f"{question.question}优点", "通用优点"],
                    weaknesses_json=[f"{question.question}不足"],
                )
            )
        self.db.commit()

        with self.assertLogs("app.modules.interview.service", level="ERROR"):
            report = get_interview_report(
                self.db, session.id, ai_chat=lambda *_args: (_ for _ in ()).throw(RuntimeError("down"))
            )

        self.assertEqual(report.strengths, [f"第 {index} 题优点" for index in range(5)])
        self.assertEqual(len(report.weaknesses), 5)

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

    def _create_knowledge_base(
        self,
        name: str,
        chunk_contents: list[str],
        status: str = "parsed",
        questions: list[str | None] | None = None,
    ) -> KnowledgeBase:
        knowledge_base = KnowledgeBase(
            id=str(uuid4()),
            name=name,
            file_name=f"{name}.md",
            file_path=f"storage/knowledge/{name}.md",
            file_size=100,
            status=status,
            embedding_status="succeeded" if status == "parsed" else "pending",
        )
        self.db.add(knowledge_base)
        for index, content in enumerate(chunk_contents):
            question = questions[index] if questions else None
            self.db.add(
                DocumentChunk(
                    document_id=knowledge_base.id,
                    chunk_index=index,
                    content=content,
                    metadata_json={"question": question} if question else {},
                )
            )
        self.db.commit()
        return knowledge_base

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
