"""Genie chat API: POST /api/agent/chat streams Server-Sent Events (one JSON object per event).

Request:  {"conversation_id"?: str, "message": str, "action"?: {"type": "confirm_order", "confirmation_id": str}}
The Confirm button in the UI sends `action`; typing a clear "yes" works too (see agent/policy.py).
"""
import json
import uuid
from datetime import datetime, timezone
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.genie import CONFIRM_BUTTON_TEXT, ConversationData, run_turn
from app.auth.deps import get_current_user
from app.db import SessionLocal
from app.models import Conversation, User

router = APIRouter(prefix="/api/agent", tags=["agent"])
_bearer = HTTPBearer(auto_error=False)


class ChatAction(BaseModel):
    type: Literal["confirm_order"]
    confirmation_id: str = Field(..., max_length=64)


class ChatIn(BaseModel):
    conversation_id: str | None = Field(None, max_length=36)
    message: str = Field("", max_length=2000)
    action: ChatAction | None = None
    voice: bool = False  # the reply will be read aloud: short sentences, Hindi in Devanagari


def _profile(user: User) -> dict:
    a = user.default_address
    return {"name": user.name, "diet": user.diet, "allergens": list(user.allergens),
            "default_budget": user.default_budget,
            "address": f"{a.label}: {a.line1}, {a.city}" if a else None}


def _load(user_id: int, conversation_id: str | None) -> tuple[str, ConversationData, list]:
    with SessionLocal() as db:
        if conversation_id:
            c = db.get(Conversation, conversation_id)
            if c is None or c.user_id != user_id:  # per-user isolation
                raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
            return c.id, ConversationData(contents=c.contents, state=c.state), c.transcript
        cid = str(uuid.uuid4())
        db.add(Conversation(id=cid, user_id=user_id, contents=[], transcript=[], state={}))
        db.commit()
        return cid, ConversationData(), []


def _save(cid: str, conv: ConversationData, transcript: list) -> None:
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        c.contents, c.state, c.transcript = conv.contents, conv.state, transcript
        c.updated_at = datetime.now(timezone.utc)
        db.commit()


@router.post("/chat")
async def chat(body: ChatIn, user: User = Depends(get_current_user),
               creds: HTTPAuthorizationCredentials = Depends(_bearer)) -> StreamingResponse:
    message = body.message.strip() or (CONFIRM_BUTTON_TEXT if body.action else "")
    if not message:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "message is empty")
    profile, user_id = _profile(user), user.id
    cid, conv, transcript = await anyio.to_thread.run_sync(_load, user_id, body.conversation_id)
    action = body.action.model_dump() if body.action else None

    async def events():
        turn = {"role": "assistant", "text": "", "tools": [], "metrics": None, "error": None}
        transcript.append({"role": "user", "text": message, "action": action})
        yield _sse({"type": "start", "conversation_id": cid})
        try:
            async for ev in run_turn(token=creds.credentials, profile=profile, conv=conv,
                                     message=message, action=action, voice=body.voice):
                if ev["type"] == "text":
                    turn["text"] += ev["delta"]
                elif ev["type"] == "tool_call":
                    turn["tools"].append({k: ev[k] for k in ("id", "name", "args")})
                elif ev["type"] == "tool_result":
                    for t in turn["tools"]:
                        if t["id"] == ev["id"]:
                            t.update(ok=ev["ok"], data=ev["data"], duration_ms=ev["duration_ms"],
                                     blocked=ev["blocked"])
                elif ev["type"] == "done":
                    turn["metrics"] = ev["metrics"]
                elif ev["type"] == "error":
                    turn["error"] = ev["message"]
                yield _sse(ev)
        finally:  # also runs if the browser disconnects mid-stream
            transcript.append(turn)
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(_save, cid, conv, transcript)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


class ConversationSummary(BaseModel):
    id: str
    updated_at: str
    preview: str


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(user: User = Depends(get_current_user)) -> list[ConversationSummary]:
    with SessionLocal() as db:
        rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id)
                          .order_by(Conversation.updated_at.desc()).limit(20))
        return [ConversationSummary(id=c.id, updated_at=c.updated_at.isoformat(),
                                    preview=next((m["text"][:80] for m in c.transcript if m["role"] == "user"), ""))
                for c in rows]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(get_current_user)) -> dict:
    with SessionLocal() as db:
        c = db.get(Conversation, conversation_id)
        if c is None or c.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "conversation not found")
        pending = (c.state or {}).get("pending")
        return {"id": c.id, "transcript": c.transcript,
                "pending_confirmation_id": pending["confirmation_id"] if pending else None}
