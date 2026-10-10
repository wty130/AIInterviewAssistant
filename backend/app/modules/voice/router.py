import json
import logging
import re
import time
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.common.response import success
from app.core.database import get_db
from app.modules.interview.reporting import queue_report_if_finished, run_interview_report
from app.modules.voice.service import (
    get_voice_config,
    reply_to_utterance,
    start_voice_interview,
    stop_voice_interview,
    verify_llm_api_key,
)

router = APIRouter()
logger = logging.getLogger(__name__)
FALLBACK_REPLY = "抱歉，我这边刚才没处理好，请把你的回答再说一遍。"
_SENTENCE = re.compile(r"[^。！？!?；;]+[。！？!?；;]?")


@router.get("/interviews/voice/config")
def voice_config():
    return success(get_voice_config().model_dump())


@router.post("/interviews/{session_id}/voice/start")
def start_voice(session_id: str, db: Session = Depends(get_db)):
    return success(start_voice_interview(db, session_id).model_dump(), message="started")


@router.post("/interviews/{session_id}/voice/stop")
def stop_voice(session_id: str, background_tasks: BackgroundTasks, finish: bool = False, db: Session = Depends(get_db)):
    stop_voice_interview(db, session_id, finish=finish)
    if finish and queue_report_if_finished(db, session_id):
        background_tasks.add_task(run_interview_report, session_id)
    return success(message="stopped")


@router.post("/voice/llm")
def voice_llm(
    session_id: str,
    background_tasks: BackgroundTasks,
    payload: dict = Body(...),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """CustomLLM endpoint called by the Volcengine agent once per candidate utterance; answers in OpenAI SSE format."""
    if not verify_llm_api_key(session_id, authorization):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid key")
    try:
        reply = reply_to_utterance(db, session_id, payload.get("messages") or [])
    except Exception:
        # The call must keep going; the candidate is asked to repeat instead of hearing silence.
        logger.exception("Voice turn failed for session %s", session_id)
        db.rollback()
        reply = FALLBACK_REPLY
    if queue_report_if_finished(db, session_id):
        background_tasks.add_task(run_interview_report, session_id)
    return StreamingResponse(_sse_events(reply), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _sse_events(text: str):
    completion_id = f"chatcmpl-{uuid4().hex}"
    created = int(time.time())

    def chunk(delta: dict, finish_reason: str | None = None) -> str:
        data = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": "ai-interviewer",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
        }
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    yield chunk({"role": "assistant"})
    # Sentence by sentence, so speech synthesis can start on the first one.
    for sentence in _SENTENCE.findall(text):
        yield chunk({"content": sentence})
    yield chunk({}, "stop")
    yield "data: [DONE]\n\n"
