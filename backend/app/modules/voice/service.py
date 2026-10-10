"""Voice interviews on Volcengine RTC conversational AI.

The browser joins an RTC room; Volcengine's agent in the room recognizes speech, calls our CustomLLM
endpoint (/api/voice/llm) for every finished utterance, and speaks the reply. The endpoint does not chat
freely: it records the utterance as the answer to the current question (which may add a follow-up, as in
text interviews) and replies with the next question, so voice interviews share questions, follow-ups,
evaluation and reports with text interviews.
"""

import hashlib
import hmac
import logging
import re
from uuid import uuid4

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ai.client import chat_json
from app.modules.ai.interview_prompts import INTERVIEW_SYSTEM_PROMPT, build_voice_turn_prompt
from app.modules.interview.models import InterviewQuestion, InterviewSession
from app.modules.interview.schemas import InterviewAnswerCreate
from app.modules.interview.service import _get_session_or_404, finish_interview_session, submit_interview_answer
from app.modules.voice.rtc_token import build_rtc_token
from app.modules.voice.volc_openapi import VolcApiError, call_rtc_api

logger = logging.getLogger(__name__)

AGENT_USER_ID = "interviewer"
LLM_PATH = "/api/voice/llm"
# The agent leaves this long after the candidate dropped out of the room, so an abandoned call stops costing.
IDLE_TIMEOUT_SECONDS = 60
STAGE_TRANSITIONS = {
    "technical": "好，我们进入技术问题环节。",
    "project": "接下来聊聊你的项目经历。",
    # The fixed reverse-stage question opens with its own wrap-up.
    "reverse": "好的。",
}
CLOSING_MESSAGE = "好的，今天的面试就到这里，感谢你的时间。系统正在为你生成复盘报告，可以结束通话了。"
REPEAT_PATTERN = re.compile(r"(再说一遍|重复一下|没听清|再问一遍|题目是什么|问题是什么)")
# Utterances that are not (complete) answers; the interviewer replies and stays on the same question.
NON_ANSWER_INTENTS = {"partial", "repeat", "clarify", "check", "wait"}
DEFAULT_INTENT_REPLIES = {
    "partial": "嗯，你继续说。",
    "clarify": "这道题想考察你对这个问题的理解，按你的思路回答就可以。",
    "check": "能听到，请开始回答。",
    "wait": "好的，不着急，想好了再说。",
}
# Markdown that a speech engine would read out literally.
_UNSPOKEN = re.compile(r"[`*#>|]+")


class VoiceConfigOut(BaseModel):
    enabled: bool


class VoiceStartOut(BaseModel):
    app_id: str
    room_id: str
    user_id: str
    token: str
    agent_user_id: str


def get_voice_config() -> VoiceConfigOut:
    return VoiceConfigOut(enabled=settings.voice_interview_enabled)


def llm_api_key(session_id: str) -> str:
    """Per-session key the agent sends back as a Bearer token, so only our own calls reach the endpoint."""
    return hmac.new(settings.volc_secret_access_key.encode(), session_id.encode(), hashlib.sha256).hexdigest()


def verify_llm_api_key(session_id: str, authorization: str | None) -> bool:
    expected = f"Bearer {llm_api_key(session_id)}"
    return bool(settings.volc_secret_access_key) and hmac.compare_digest(authorization or "", expected)


def start_voice_interview(db: Session, session_id: str) -> VoiceStartOut:
    if not settings.voice_interview_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="语音面试未配置，请在 backend/.env 中填写火山引擎 RTC 配置",
        )
    session = _get_session_or_404(db, session_id)
    if session.mode != "voice":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="这不是语音面试")
    if session.status == "finished":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="面试已结束")
    question = _next_question(session)
    if question is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请先生成面试题")

    # A reconnect gets a fresh room; the previous agent is stopped so it does not keep talking into the old one.
    _stop_agent(session)
    state = {"room_id": f"interview-{uuid4().hex[:16]}", "user_id": f"candidate-{uuid4().hex[:12]}", "task_id": uuid4().hex}
    welcome = ("我们继续刚才的面试。" if session.answers else "你好，我是今天的面试官，我们开始吧。") + spoken(question.question)
    try:
        call_rtc_api(
            settings.volc_access_key_id,
            settings.volc_secret_access_key,
            "StartVoiceChat",
            _start_payload(session, state, welcome),
        )
    except VolcApiError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    session.voice_state_json = {**state, "agent_user_id": AGENT_USER_ID}
    db.commit()
    return VoiceStartOut(
        app_id=settings.volc_rtc_app_id,
        room_id=state["room_id"],
        user_id=state["user_id"],
        token=build_rtc_token(settings.volc_rtc_app_id, settings.volc_rtc_app_key, state["room_id"], state["user_id"]),
        agent_user_id=AGENT_USER_ID,
    )


def stop_voice_interview(db: Session, session_id: str, finish: bool) -> None:
    """Stop the agent; with finish, also end the interview (the caller queues the report)."""
    session = _get_session_or_404(db, session_id)
    _stop_agent(session)
    session.voice_state_json = None
    db.commit()
    if finish and session.status != "finished":
        finish_interview_session(db, session.id)


def reply_to_utterance(db: Session, session_id: str, messages: list, ai_chat=None) -> str:
    """Handle the candidate's latest utterance and return what the interviewer says next.

    Utterances are classified first: only a complete answer is recorded (and may get a follow-up). A
    request to repeat, a question about the question, a sound check or "let me think" is answered on the
    spot, and an answer cut off by a pause is kept and joined with what the candidate says next.
    """
    ai_chat = ai_chat or chat_json
    session = _get_session_or_404(db, session_id)
    if session.status == "finished":
        return CLOSING_MESSAGE
    question = _next_question(session)
    if question is None:
        return CLOSING_MESSAGE

    utterance = _latest_user_text(messages)
    if not utterance:
        return spoken(question.question)
    if REPEAT_PATTERN.search(utterance) and len(utterance) <= 20:
        return "好的，我再说一遍。" + spoken(question.question)

    pending = (session.voice_state_json or {}).get("pending_answer", "")
    intent, reply = _classify_utterance(question, pending, utterance, ai_chat)
    if intent == "repeat":
        return "好的，我再说一遍。" + spoken(question.question)
    if intent == "partial":
        _set_pending_answer(session, f"{pending}{utterance}")
        db.commit()
    if intent in NON_ANSWER_INTENTS:
        return reply or DEFAULT_INTENT_REPLIES[intent]

    _set_pending_answer(session, "")
    submit_interview_answer(
        db, session.id, InterviewAnswerCreate(question_id=question.id, answer_text=f"{pending}{utterance}")
    )
    db.refresh(session)
    next_question = _next_question(session)
    if next_question is None:
        if session.status != "finished":
            finish_interview_session(db, session.id)
        return CLOSING_MESSAGE
    if next_question.parent_question_id:
        return spoken(next_question.question)
    transition = STAGE_TRANSITIONS.get(next_question.stage or "") if next_question.stage != question.stage else None
    return (transition or "好的，下一个问题。") + spoken(next_question.question)


def _classify_utterance(question: InterviewQuestion, pending: str, utterance: str, ai_chat) -> tuple[str, str]:
    """The utterance's intent and the interviewer's reply to it; a failed call counts it as an answer."""
    try:
        result = ai_chat(INTERVIEW_SYSTEM_PROMPT, build_voice_turn_prompt(spoken(question.question), pending, utterance))
    except Exception as exc:
        logger.warning("Classifying a voice utterance failed: %s", exc)
        return "answer", ""
    intent = str(result.get("intent") or "").strip() if isinstance(result, dict) else ""
    if intent not in NON_ANSWER_INTENTS:
        return "answer", ""
    return intent, spoken(str(result.get("reply") or ""))


def _set_pending_answer(session: InterviewSession, text: str) -> None:
    # Reassigned rather than mutated, so the JSON column change is saved.
    session.voice_state_json = {**(session.voice_state_json or {}), "pending_answer": text}


def spoken(text: str) -> str:
    return _UNSPOKEN.sub("", text).strip()


def _next_question(session: InterviewSession) -> InterviewQuestion | None:
    answered = {answer.question_id for answer in session.answers}
    return next((question for question in session.questions if question.id not in answered), None)


def _latest_user_text(messages: list) -> str:
    for message in reversed(messages or []):
        if isinstance(message, dict) and message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, list):
                content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
            return str(content or "").strip()
    return ""


def _stop_agent(session: InterviewSession) -> None:
    state = session.voice_state_json or {}
    if not state.get("task_id"):
        return
    try:
        call_rtc_api(
            settings.volc_access_key_id,
            settings.volc_secret_access_key,
            "StopVoiceChat",
            {"AppId": settings.volc_rtc_app_id, "RoomId": state["room_id"], "TaskId": state["task_id"]},
        )
    except VolcApiError as exc:
        # Usually the task already ended (idle timeout); nothing else to clean up.
        logger.info("Stopping voice task for session %s: %s", session.id, exc)


def _start_payload(session: InterviewSession, state: dict, welcome: str) -> dict:
    base_url = settings.voice_public_base_url.rstrip("/")
    return {
        "AppId": settings.volc_rtc_app_id,
        "RoomId": state["room_id"],
        "TaskId": state["task_id"],
        "AgentConfig": {
            "UserId": AGENT_USER_ID,
            "TargetUserId": [state["user_id"]],
            "WelcomeMessage": welcome,
            "IdleTimeout": IDLE_TIMEOUT_SECONDS,
            "EnableConversationStateCallback": True,
        },
        "Config": {
            "ASRConfig": {
                "Provider": "volcano",
                "ProviderParams": {"Mode": "bigmodel", "ApiResourceId": "volc.bigasr.sauc.duration", "StreamMode": 2},
                "VADConfig": {"SilenceTime": settings.voice_silence_ms},
            },
            "TTSConfig": {
                "Provider": "volcano_bidirection",
                "ProviderParams": {
                    "ResourceId": "volc.service_type.10029",
                    "audio": {"voice_type": settings.voice_tts_voice_type, "speech_rate": 0},
                },
            },
            "LLMConfig": {
                "Mode": "CustomLLM",
                "Url": f"{base_url}{LLM_PATH}?session_id={session.id}",
                "APIKey": llm_api_key(session.id),
                "ModelName": "ai-interviewer",
                "HistoryLength": 2,
                # The free ngrok domain shows a browser warning page unless this header is present.
                "ExtraHeader": {"ngrok-skip-browser-warning": "true"},
            },
            "SubtitleConfig": {"DisableRTSSubtitle": False, "SubtitleMode": 0},
            "InterruptMode": 0,
        },
    }
