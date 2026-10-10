import json
import unittest
from datetime import datetime, timezone
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.modules.interview.schemas import InterviewCreate
from app.modules.interview.service import create_interview_session, generate_interview_questions, get_interview_session
from app.modules.voice import service as voice_service
from app.modules.voice.rtc_token import build_rtc_token
from app.modules.voice.volc_openapi import sign_request

VOICE_SETTINGS = {
    "volc_rtc_app_id": "0123456789abcdef01234567",
    "volc_rtc_app_key": "app-key",
    "volc_access_key_id": "AK",
    "volc_secret_access_key": "SK",
    "voice_public_base_url": "https://example.ngrok-free.dev/",
}


class RtcTokenTest(unittest.TestCase):
    def test_token_matches_the_reference_implementation(self):
        # Produced by token.js from volcengine/rtc-aigc-demo with the same inputs.
        expected = (
            "0010123456789abcdef01234567PAAVzVsHAPFTZYBCVWUGAHJvb20tMQYAdXNlci0xBQAAAAAAAAABAAAAAAACAAAAAAADAAAAAAAEAAAAAAAg"
            "AO9ugoD5fil+xOf1R4OkgUyAmnkDBjoe2PNJtZoaCm/E"
        )
        token = build_rtc_token("0123456789abcdef01234567", "secretkey", "room-1", "user-1", now=1700000000, nonce=123456789)

        self.assertEqual(token, expected)

    def test_signed_headers_cover_the_body_and_date(self):
        headers = sign_request("AK", "SK", {"Action": "StartVoiceChat", "Version": "2025-06-01"}, b"{}",
                               now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))

        self.assertEqual(headers["X-Date"], "20260102T030405Z")
        self.assertTrue(headers["Authorization"].startswith("HMAC-SHA256 Credential=AK/20260102/cn-north-1/rtc/request, "))
        self.assertIn("SignedHeaders=content-type;host;x-content-sha256;x-date", headers["Authorization"])


class VoiceInterviewTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
        for name, value in VOICE_SETTINGS.items():
            patcher = mock.patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Follow-up decisions call the model inside submit_interview_answer; never follow up here.
        patcher = mock.patch("app.modules.interview.service.chat_json", return_value={"needFollowUp": False})
        patcher.start()
        self.addCleanup(patcher.stop)

        self.session = create_interview_session(
            self.db, InterviewCreate(skill_id="java-backend", mode="voice", duration_minutes=15, follow_up_count=1)
        )
        topics = ["`HashMap` 的扩容机制是怎样的？", "线程池的拒绝策略有哪些，各自适合什么场景？", "MySQL 的 MVCC 是怎么实现的？"]
        reply = {"questions": [{"stage": "technical", "question": topic} for topic in topics[: self.session.question_count]]}
        generate_interview_questions(self.db, self.session.id, ai_chat=lambda *_: reply)
        self.questions = get_interview_session(self.db, self.session.id).questions

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.close()

    def _say(self, text, intent="answer", reply=""):
        messages = [{"role": "assistant", "content": "问题"}, {"role": "user", "content": text}]
        classify = mock.Mock(return_value={"intent": intent, "reply": reply})
        return voice_service.reply_to_utterance(self.db, self.session.id, messages, ai_chat=classify)

    def test_utterances_answer_questions_in_order_and_end_the_interview(self):
        replies = [self._say(f"回答{i}") for i in range(len(self.questions))]

        detail = get_interview_session(self.db, self.session.id)
        self.assertEqual([answer.answer_text for answer in detail.answers], [f"回答{i}" for i in range(len(self.questions))])
        # Stage changes are announced, and markdown is stripped from what is spoken.
        self.assertTrue(replies[0].startswith("好，我们进入技术问题环节。"))
        self.assertIn("HashMap 的扩容机制", replies[0])
        self.assertNotIn("`", replies[0])
        self.assertTrue(replies[1].startswith("好的，下一个问题。"))
        self.assertEqual(replies[-1], voice_service.CLOSING_MESSAGE)
        self.assertEqual(detail.status, "finished")
        self.assertEqual(self._say("还有吗"), voice_service.CLOSING_MESSAGE)

    def test_follow_ups_are_spoken_without_a_transition(self):
        self._say("我是张三")
        with mock.patch(
            "app.modules.interview.service.chat_json", return_value={"needFollowUp": True, "question": "为什么这样设计？"}
        ):
            reply = self._say("回答技术问题")

        self.assertEqual(reply, "为什么这样设计？")

    def test_asking_to_repeat_does_not_record_an_answer(self):
        reply = self._say("不好意思没听清，能再说一遍吗")

        self.assertTrue(reply.startswith("好的，我再说一遍。"))
        self.assertEqual(get_interview_session(self.db, self.session.id).answers, [])

    def test_sound_checks_and_questions_about_the_question_do_not_count_as_answers(self):
        check = self._say("你好，能听到吗？", intent="check", reply="能听到，请开始回答。")
        clarify = self._say("是说工作经历吗", intent="clarify", reply="对，重点讲和岗位相关的经历。")
        wait = self._say("我想一下", intent="wait", reply="")

        self.assertEqual(check, "能听到，请开始回答。")
        self.assertEqual(clarify, "对，重点讲和岗位相关的经历。")
        self.assertEqual(wait, voice_service.DEFAULT_INTENT_REPLIES["wait"])
        self.assertEqual(get_interview_session(self.db, self.session.id).answers, [])

    def test_an_answer_cut_off_by_a_pause_is_joined_with_the_rest(self):
        self.assertEqual(self._say("我做了三年后端，", intent="partial"), "嗯，你继续说。")
        self._say("主要负责订单系统。")

        answers = get_interview_session(self.db, self.session.id).answers
        self.assertEqual([answer.answer_text for answer in answers], ["我做了三年后端，主要负责订单系统。"])

    def test_a_failed_classification_treats_the_utterance_as_an_answer(self):
        def failing(*_):
            raise RuntimeError("model down")

        with self.assertLogs("app.modules.voice.service", level="WARNING"):
            voice_service.reply_to_utterance(self.db, self.session.id, [{"role": "user", "content": "我叫张三"}], ai_chat=failing)

        self.assertEqual(len(get_interview_session(self.db, self.session.id).answers), 1)

    def test_llm_endpoint_requires_the_session_key_and_streams_openai_chunks(self):
        app.dependency_overrides[get_db] = lambda: self.db
        patcher = mock.patch("app.modules.voice.service.chat_json", return_value={"intent": "answer", "reply": ""})
        patcher.start()
        self.addCleanup(patcher.stop)
        client = TestClient(app)
        url = f"/api/voice/llm?session_id={self.session.id}"
        body = {"messages": [{"role": "user", "content": "我是张三"}], "stream": True}

        self.assertEqual(client.post(url, json=body, headers={"Authorization": "Bearer wrong"}).status_code, 401)

        response = client.post(url, json=body, headers={"Authorization": f"Bearer {voice_service.llm_api_key(self.session.id)}"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        events = [line[6:] for line in response.text.split("\n\n") if line.startswith("data: ")]
        self.assertEqual(events[-1], "[DONE]")
        chunks = [json.loads(event) for event in events[:-1]]
        self.assertEqual(chunks[0]["choices"][0]["delta"], {"role": "assistant"})
        self.assertEqual(chunks[-1]["choices"][0]["finish_reason"], "stop")
        spoken = "".join(chunk["choices"][0]["delta"].get("content", "") for chunk in chunks)
        self.assertIn("HashMap", spoken)

    def test_start_sends_the_interview_configuration_and_returns_a_room_token(self):
        with mock.patch("app.modules.voice.service.call_rtc_api", return_value={}) as call:
            started = voice_service.start_voice_interview(self.db, self.session.id)

        action, payload = call.call_args.args[2], call.call_args.args[3]
        self.assertEqual(action, "StartVoiceChat")
        self.assertEqual(payload["AgentConfig"]["TargetUserId"], [started.user_id])
        self.assertIn("自我介绍", payload["AgentConfig"]["WelcomeMessage"])
        llm = payload["Config"]["LLMConfig"]
        self.assertEqual(llm["Mode"], "CustomLLM")
        self.assertEqual(llm["Url"], f"https://example.ngrok-free.dev/api/voice/llm?session_id={self.session.id}")
        self.assertEqual(llm["APIKey"], voice_service.llm_api_key(self.session.id))
        self.assertTrue(started.token.startswith("001" + VOICE_SETTINGS["volc_rtc_app_id"]))

        # Restarting the call stops the previous agent first.
        with mock.patch("app.modules.voice.service.call_rtc_api", return_value={}) as call:
            voice_service.start_voice_interview(self.db, self.session.id)
        self.assertEqual([c.args[2] for c in call.call_args_list], ["StopVoiceChat", "StartVoiceChat"])

    def test_text_interviews_cannot_start_a_call(self):
        text_session = create_interview_session(self.db, InterviewCreate(skill_id="java-backend", duration_minutes=15))
        with self.assertRaises(Exception) as raised:
            voice_service.start_voice_interview(self.db, text_session.id)
        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
