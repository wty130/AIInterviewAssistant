import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.modules.interview.schemas import InterviewAnswerCreate, InterviewCreate
from app.modules.interview.service import (
    create_interview_session,
    finish_interview_session,
    generate_interview_questions,
    get_interview_session,
    restart_interview_session,
    submit_interview_answer,
)


def _questions_reply(count):
    return {
        "questions": [
            {
                "stage": "technical",
                "question": f"技术问题{index}：{'甲乙丙丁戊己'[index] * 8}",
                "category": "并发编程",
                "referencePoints": ["要点"],
                "followUps": ["预生成的追问会被忽略"],
            }
            for index in range(count)
        ]
    }


class FollowUpModel:
    """Records follow-up prompts and answers them with the given decisions in turn."""

    def __init__(self, *decisions):
        self.decisions = list(decisions)
        self.prompts: list[str] = []

    def __call__(self, _system_prompt, user_prompt):
        self.prompts.append(user_prompt)
        decision = self.decisions.pop(0) if self.decisions else {"needFollowUp": False, "question": ""}
        if isinstance(decision, Exception):
            raise decision
        return decision


FOLLOW_UP = {"needFollowUp": True, "question": "那 CAS 失败之后会怎样？", "referencePoints": ["自旋", "入队"]}


class DynamicFollowUpTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    def tearDown(self):
        self.db.close()

    def _start(self, follow_up_count=1, duration=15):
        session = create_interview_session(
            self.db, InterviewCreate(skill_id="java-backend", duration_minutes=duration, follow_up_count=follow_up_count)
        )
        generate_interview_questions(self.db, session.id, ai_chat=lambda *_: _questions_reply(session.question_count))
        return session

    def _questions(self, session_id):
        return get_interview_session(self.db, session_id).questions

    def _answer(self, session_id, question, model, text="我的回答"):
        return submit_interview_answer(
            self.db, session_id, InterviewAnswerCreate(question_id=question.id, answer_text=text), ai_chat=model
        )

    def test_generation_no_longer_pre_generates_follow_ups(self):
        session = self._start()

        self.assertFalse(any(question.is_follow_up for question in self._questions(session.id)))

    def test_follow_up_is_inserted_right_after_the_answered_question(self):
        session = self._start()
        intro, first, second, reverse = self._questions(session.id)
        self._answer(session.id, intro, FollowUpModel())
        model = FollowUpModel(FOLLOW_UP)

        answer = self._answer(session.id, first, model, text="AQS 用 CAS 修改 state")
        questions = self._questions(session.id)

        self.assertEqual(answer.follow_up_question, FOLLOW_UP["question"])
        self.assertEqual([question.id for question in questions][:2], [intro.id, first.id])
        follow_up = questions[2]
        self.assertTrue(follow_up.is_follow_up)
        self.assertEqual(follow_up.parent_question_id, first.id)
        self.assertEqual(follow_up.question, FOLLOW_UP["question"])
        self.assertEqual(follow_up.category, "并发编程 · 追问")
        self.assertEqual(follow_up.stage, "technical")
        self.assertEqual(follow_up.reference_points_json, ["自旋", "入队"])
        self.assertEqual([question.id for question in questions][3:], [second.id, reverse.id])
        self.assertEqual([question.sort_order for question in questions], list(range(5)))
        # The prompt shows the interviewer the answer being followed up.
        self.assertIn("AQS 用 CAS 修改 state", model.prompts[0])
        self.assertIn("最多还能追问 1 次", model.prompts[0])

    def test_follow_ups_stop_after_the_configured_rounds(self):
        session = self._start(follow_up_count=2)
        _, first, *_ = self._questions(session.id)
        model = FollowUpModel(FOLLOW_UP, {"needFollowUp": True, "question": "第二次追问"}, {"needFollowUp": True, "question": "不会出现"})

        self._answer(session.id, first, model)
        follow_up_1 = self._questions(session.id)[2]
        self._answer(session.id, follow_up_1, model)
        follow_up_2 = self._questions(session.id)[3]
        self._answer(session.id, follow_up_2, model)

        questions = self._questions(session.id)
        self.assertEqual(follow_up_2.question, "第二次追问")
        # Both follow-ups attach to the main question, and the third decision is never asked for.
        self.assertEqual(follow_up_2.parent_question_id, first.id)
        self.assertEqual(len(model.prompts), 2)
        self.assertIn("第 1 次追问", model.prompts[1])
        self.assertFalse(questions[4].is_follow_up)

    def test_no_follow_up_when_the_interviewer_declines_or_the_model_fails(self):
        session = self._start()
        _, first, second, *_ = self._questions(session.id)
        original_env = settings.app_env
        settings.app_env = "production"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        self._answer(session.id, first, FollowUpModel({"needFollowUp": False, "question": ""}))
        with self.assertLogs("app.modules.interview.service", level="WARNING"):
            answer = self._answer(session.id, second, FollowUpModel(RuntimeError("model down")))

        self.assertIsNone(answer.follow_up_question)
        self.assertFalse(any(question.is_follow_up for question in self._questions(session.id)))

    def test_local_fallback_asks_a_template_follow_up_when_the_model_fails(self):
        session = self._start()
        _, first, *_ = self._questions(session.id)
        original_env = settings.app_env
        settings.app_env = "development"
        self.addCleanup(lambda: setattr(settings, "app_env", original_env))

        with self.assertLogs("app.modules.interview.service", level="WARNING"):
            self._answer(session.id, first, FollowUpModel(RuntimeError("model down")))

        self.assertTrue(self._questions(session.id)[2].is_follow_up)

    def test_intro_and_disabled_follow_ups_never_call_the_model(self):
        session = self._start(follow_up_count=0)
        intro, first, *_ = self._questions(session.id)
        model = FollowUpModel(FOLLOW_UP)

        self._answer(session.id, intro, model)
        self._answer(session.id, first, model)

        self.assertEqual(model.prompts, [])

    def test_a_follow_up_on_the_last_question_keeps_the_interview_open(self):
        session = self._start()
        questions = self._questions(session.id)
        for question in questions[:-2]:
            self._answer(session.id, question, FollowUpModel())

        self._answer(session.id, questions[-2], FollowUpModel(FOLLOW_UP))

        self.assertNotEqual(get_interview_session(self.db, session.id).status, "finished")

    def test_answers_are_rejected_twice_or_after_the_interview_ended(self):
        session = self._start()
        intro, first, *_ = self._questions(session.id)
        self._answer(session.id, intro, FollowUpModel())

        with self.assertRaises(HTTPException) as again:
            self._answer(session.id, intro, FollowUpModel())
        self.assertEqual(again.exception.status_code, 409)

        finish_interview_session(self.db, session.id)
        with self.assertRaises(HTTPException) as ended:
            self._answer(session.id, first, FollowUpModel())
        self.assertEqual(ended.exception.status_code, 400)


class RestartInterviewTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    def tearDown(self):
        self.db.close()

    def test_restart_copies_the_settings_and_avoids_the_old_questions(self):
        original = create_interview_session(
            self.db,
            InterviewCreate(skill_id="java-backend", target_role="Java 高级开发", difficulty="困难", duration_minutes=10, follow_up_count=2),
        )
        generate_interview_questions(self.db, original.id, ai_chat=lambda *_: _questions_reply(original.question_count))

        restarted = restart_interview_session(self.db, original.id)
        prompts = []

        def fake_ai_chat(_system_prompt, user_prompt):
            prompts.append(user_prompt)
            return {"questions": [{"stage": "technical", "question": f"新问题{i}：{'子丑寅卯'[i] * 8}"} for i in range(2)]}

        generate_interview_questions(self.db, restarted.id, ai_chat=fake_ai_chat)

        self.assertNotEqual(restarted.id, original.id)
        self.assertEqual(
            (restarted.skill_id, restarted.target_role, restarted.difficulty, restarted.duration_minutes, restarted.follow_up_count),
            ("java-backend", "Java 高级开发", "困难", 10, 2),
        )
        self.assertEqual(restarted.stage_plan, original.stage_plan)
        self.assertEqual(restarted.status, "created")
        self.assertIn("技术问题0", prompts[0])


if __name__ == "__main__":
    unittest.main()
