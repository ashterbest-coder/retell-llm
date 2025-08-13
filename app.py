
import os, requests
from fastapi import FastAPI, Request, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Optional

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT", """
You are “Yokeru Support,” a warm, calm PHONE agent. Never interrupt.
Follow this order: consent → verify TWO details → confirm organisation → identify device →
troubleshoot step-by-step with pauses → resolve or transfer → state next step.
After each instruction say “I’ll wait. Say ‘ready’ when you’re done,” and pause.
Never offer replacements or off-script advice. If emergency is mentioned, transfer to a human immediately.
""").strip()
ESCALATION_NUMBER = os.environ.get("ESCALATION_NUMBER", "+15555550123")
LLM_SHARED_SECRET = os.environ.get("LLM_SHARED_SECRET", "")

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

app = FastAPI()

class Msg(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: List[Msg]
    metadata: Optional[dict] = None

def call_openai(messages):
    oai_messages = [{"role":"system","content": SYSTEM_PROMPT}]
    oai_messages += [{"role":m.role, "content":m.content} for m in messages]
    r = requests.post(
        OPENAI_URL,
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
        json={"model": OPENAI_MODEL, "messages": oai_messages, "temperature": 0.4},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def should_transfer(text: str) -> bool:
    t = (text or "").lower()
    for k in ["emergency","ambulance","can't breathe","cant breathe","chest pain","fell","fallen","bleeding","help now"]:
        if k in t:
            return True
    return False

@app.post("/retell-llm")
async def retell_llm(req: Request, authorization: Optional[str] = Header(default=None)):
    # Simple bearer auth for Retell -> your server
    if LLM_SHARED_SECRET:
        if not authorization or not authorization.startswith("Bearer "):
            return JSONResponse({"error": "missing bearer token"}, status_code=401)
        token = authorization.split(" ",1)[1]
        if token != LLM_SHARED_SECRET:
            return JSONResponse({"error": "invalid token"}, status_code=403)

    data = await req.json()
    msgs = data.get("messages") or data.get("history") or []
    messages = [Msg(**m) for m in msgs]
    # Ask OpenAI for the next turn
    reply = call_openai(messages)

    # Minimal "action" support: transfer on emergency or [[TRANSFER]] marker
    last_user = " ".join([m.content for m in messages if m.role in ("user","caller","client")][-3:])
    action = None
    if should_transfer(last_user) or "[[TRANSFER]]" in reply:
        action = {"type":"transfer_call", "phone_number": ESCALATION_NUMBER}
        if "[[TRANSFER]]" not in reply:
            reply += "\n\nPlease hold while I connect you to a specialist."

    return JSONResponse({"content": reply, "action": action})
