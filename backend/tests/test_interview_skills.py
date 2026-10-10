import unittest

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.interview.models import InterviewQuestion
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate
from app.modules.interview.service import (
    create_interview_session,
    evaluate_interview_answer,
    generate_interview_questions,
    get_interview_session,
    preview_stage_plan,
)
from app.modules.interview.skills import category_quota, difficulty_quota, get_skill, list_skills
from app.modules.interview.stages import plan_stages, split_by_weight
from app.modules.resume.models import Resume, ResumeAnalysis


def _question(text, stage="technical", category="JVM", follow_ups=None):
    return {
        "stage": stage,
        "question": text,
        "category": category,
        "difficulty": "中等",
        "referencePoints": ["要点"],
        "followUps": follow_ups or [],
    }


class StagePlanTest(unittest.TestCase):
    def test_split_by_weight_always_adds_up_to_the_total(self):
        for total in range(0, 40):
            parts = split_by_weight(total, {"a": 0.1, "b": 0.55, "c": 0.35})
            self.assertEqual(sum(parts.values()), total)

    def test_plan_splits_duration_across_all_stages(self):
        plans = plan_stages(45, follow_up_count=1, has_technical=True, has_project=True)

        self.assertEqual([plan.stage for plan in plans], ["intro", "technical", "project", "reverse"])
        self.assertEqual(sum(plan.minutes for plan in plans), 45)
        self.assertEqual(plans[0].question_count, 1)
        self.assertEqual(plans[-1].question_count, 1)
        self.assertGreater(plans[1].question_count, plans[2].question_count)

    def test_plan_without_resume_gives_project_time_to_technical(self):
        with_resume = plan_stages(40, follow_up_count=0, has_technical=True, has_project=True)
        without_resume = plan_stages(40, follow_up_count=0, has_technical=True, has_project=False)

        self.assertNotIn("project", [plan.stage for plan in without_resume])
        technical = {plan.stage: plan.minutes for plan in with_resume}
        self.assertEqual(
            next(plan.minutes for plan in without_resume if plan.stage == "technical"),
            technical["technical"] + technical["project"],
        )

    def test_longer_interviews_and_fewer_follow_ups_mean_more_questions(self):
        def main_questions(duration, follow_ups):
            plans = plan_stages(duration, follow_ups, has_technical=True, has_project=False)
            return sum(plan.question_count for plan in plans if plan.stage == "technical")

        self.assertLess(main_questions(20, 1), main_questions(60, 1))
        self.assertLess(main_questions(45, 2), main_questions(45, 0))
        self.assertLessEqual(main_questions(90, 0), 20)


class SkillDefinitionTest(unittest.TestCase):
    def test_bundled_skills_load_with_valid_scope(self):
        skills = list_skills()

        self.assertGreaterEqual(len(skills), 10)
        for skill in skills:
            self.assertTrue(skill.guide, skill.id)
            self.assertAlmostEqual(sum(category.weight for category in skill.categories), 1.0, places=6, msg=skill.id)
            self.assertAlmostEqual(sum(skill.difficulty_mix.values()), 1.0, places=6, msg=skill.id)

    def test_quotas_add_up_to_the_question_count(self):
        skill = get_skill("java-backend")
        for count in range(1, 15):
            self.assertEqual(sum(n for _, n in category_quota(skill, count)), count)
            for preference in ("简单", "中等", "困难"):
                self.assertEqual(sum(n for _, n in difficulty_quota(skill, preference, count)), count)

    def test_difficulty_preference_shifts_the_mix(self):
        skill = get_skill("java-backend")
        easy = dict(difficulty_quota(skill, "简单", 10))
        hard = dict(difficulty_quota(skill, "困难", 10))

        self.assertGreater(easy.get("简单", 0), hard.get("简单", 0))
        self.assertGreater(hard.get("困难", 0), easy.get("困难", 0))


class SkillInterviewTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    def tearDown(self):
        self.db.close()

    def test_skill_requires_a_duration(self):
        with self.assertRaises(ValidationError):
            InterviewCreate(skill_id="java-backend")
        InterviewCreate(skill_id="java-backend", duration_minutes=30)

    def test_create_skill_session_plans_stages(self):
        session = create_interview_session(
            self.db,
            InterviewCreate(skill_id="java-backend", target_role="Java 后端开发", duration_minutes=30, follow_up_count=1),
        )

        self.assertEqual(session.skill_id, "java-backend")
        self.assertEqual(session.source_title, "Java 后端")
        self.assertEqual([item.stage for item in session.stage_plan], ["intro", "technical", "reverse"])
        technical = next(item for item in session.stage_plan if item.stage == "technical")
        self.assertEqual(session.question_count, technical.question_count)

    def test_preview_matches_created_plan(self):
        preview = preview_stage_plan(45, 1, "java-backend", has_resume=True, has_knowledge=False)
        session = create_interview_session(
            self.db,
            InterviewCreate(
                skill_id="java-backend",
                resume_id=self._create_analyzed_resume().id,
                duration_minutes=45,
                follow_up_count=1,
            ),
        )

        self.assertEqual(preview, session.stage_plan)
        self.assertIn("resume.pdf", session.source_title)

    def test_generate_skill_questions_with_intro_and_reverse_around_them(self):
        session = create_interview_session(
            self.db,
            InterviewCreate(skill_id="java-backend", target_role="Java 后端开发", duration_minutes=20, follow_up_count=1),
        )
        technical_count = session.question_count
        prompts = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {
                "questions": [
                    _question(f"第 {index} 个不同主题的技术问题：{'甲乙丙丁戊己庚辛壬癸'[index] * 6}",
                              follow_ups=[{"question": f"追问 {index}", "referencePoints": ["深入"]}])
                    for index in range(technical_count)
                ]
            }

        generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)
        detail = get_interview_session(self.db, session.id)

        self.assertEqual(len(prompts), 1)
        self.assertIn("「Java 后端」方向", prompts[0])
        self.assertIn("考察要点", prompts[0])
        self.assertIn(f"共 {technical_count} 题", prompts[0])
        stages = [question.stage for question in detail.questions]
        self.assertEqual(stages[0], "intro")
        self.assertEqual(stages[-1], "reverse")
        # Follow-ups are no longer pre-generated; they are decided while answering.
        self.assertEqual(stages.count("technical"), technical_count)
        self.assertFalse(any(question.is_follow_up for question in detail.questions))
        self.assertEqual([question.sort_order for question in detail.questions], list(range(len(detail.questions))))

    def test_questions_practiced_before_are_dropped_and_topped_up(self):
        earlier = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=10))
        self.db.add(
            InterviewQuestion(
                session_id=earlier.id,
                question="HashMap 的扩容机制是怎样的？",
                category="Java 基础与集合",
                stage="technical",
                difficulty="中等",
                sort_order=0,
            )
        )
        self.db.commit()

        session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=10))
        self.assertEqual(session.question_count, 2)
        prompts = []
        replies = [
            {"questions": [_question("HashMap的扩容机制是怎样的"), _question("volatile 如何保证可见性？")]},
            {"questions": [_question("synchronized 的锁升级过程是怎样的？")]},
        ]

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return replies[len(prompts) - 1]

        generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)
        detail = get_interview_session(self.db, session.id)

        self.assertEqual(len(prompts), 2)
        self.assertIn("HashMap 的扩容机制是怎样的？", prompts[0])
        # The top-up only asks for the missing question and avoids the one already accepted.
        self.assertIn("共 1 题", prompts[1])
        self.assertIn("volatile 如何保证可见性？", prompts[1])
        technical = [question.question for question in detail.questions if question.stage == "technical"]
        self.assertEqual(technical, ["volatile 如何保证可见性？", "synchronized 的锁升级过程是怎样的？"])

    def test_other_skills_history_is_not_avoided(self):
        other = create_interview_session(self.db, InterviewCreate(skill_id="python-backend", duration_minutes=10))
        self.db.add(
            InterviewQuestion(
                session_id=other.id, question="GIL 是什么？", category="x", stage="technical", difficulty="中等", sort_order=0
            )
        )
        self.db.commit()
        session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=10))
        prompts = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {"questions": [_question("GIL 是什么？")]}

        generate_interview_questions(self.db, session.id, ai_chat=fake_ai_chat)

        self.assertNotIn("GIL 是什么？", prompts[0])

    def test_generating_twice_is_rejected_for_planned_sessions(self):
        session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=10))
        generate_interview_questions(self.db, session.id, ai_chat=lambda *_: {"questions": [_question("问题一")]})

        with self.assertRaises(Exception) as raised:
            generate_interview_questions(self.db, session.id, ai_chat=lambda *_: {"questions": [_question("问题二")]})
        self.assertEqual(raised.exception.status_code, 400)

    def test_intro_answer_is_not_scored_and_technical_uses_knowledge_rubric(self):
        session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=10))
        generate_interview_questions(self.db, session.id, ai_chat=lambda *_: {"questions": [_question("问题一")]})
        detail = get_interview_session(self.db, session.id)
        intro, technical = detail.questions[0], detail.questions[1]

        def failing_ai_chat(*_):
            raise AssertionError("intro answers must not call the model")

        intro_answer = evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=intro.id, answer_text="我是张三"), ai_chat=failing_ai_chat
        )
        self.assertIsNone(intro_answer.score)
        self.assertIn("不计分", intro_answer.feedback)

        prompts = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {"rubricScores": {"relevance": 80, "accuracy": 80, "principleDepth": 80, "technicalDepth": 80, "structure": 80}}

        technical_answer = evaluate_interview_answer(
            self.db, session.id, InterviewAnswerCreate(question_id=technical.id, answer_text="回答"), ai_chat=fake_ai_chat
        )
        self.assertIn("accuracy", prompts[0])
        self.assertEqual(technical_answer.score, 80)

    def test_local_fallback_builds_skill_questions(self):
        session = create_interview_session(
            self.db, InterviewCreate(skill_id="java-backend", duration_minutes=20, follow_up_count=1)
        )
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        def failing_ai_chat(*_):
            raise RuntimeError("model unavailable")

        generate_interview_questions(self.db, session.id, ai_chat=failing_ai_chat)

        detail = get_interview_session(self.db, session.id)
        main_technical = [q for q in detail.questions if q.stage == "technical" and not q.is_follow_up]
        self.assertEqual(len(main_technical), session.question_count)
        self.assertTrue(all("本地开发降级生成" in q.question for q in main_technical))

    def _create_analyzed_resume(self) -> Resume:
        resume = Resume(
            id="resume-1",
            file_name="resume.pdf",
            file_path="storage/resumes/resume.pdf",
            file_size=1,
            content_text="做过 Spring Boot 订单系统。",
            status="analyzed",
        )
        self.db.add_all([resume, ResumeAnalysis(resume_id=resume.id, overall_score=80, result_json={"summary": "订单系统"})])
        self.db.commit()
        return resume


if __name__ == "__main__":
    unittest.main()
