import os, json, requests
from fastapi import FastAPI, Request, Header, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Optional

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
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

app = FastAPI()

# --- Simple health checks (optional) ---
@app.get("/")
def root(): return {"ok": True}
@app.get("/health")
def health(): return {"ok": True}

# --- HTTP fallback endpoint (optional; not used by Retell LLM) ---
class Msg(BaseModel):
    role: str
    content: str
class ChatRequest(BaseModel):
    messages: List[Msg]
    metadata: Optional[dict] = None

def oai(messages: List[Msg]) -> str:
    msgs = [{"role":"system","content": SYSTEM_PROMPT}]
    msgs += [{"role":m.role,"content":m.content} for m in messages]
    if not OPENAI_API_KEY:
        return "Hello from Yokeru Support (dry-run). I received your message."
    r = requests.post(
        OPENAI_URL,
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
        json={"model": OPENAI_MODEL, "messages": msgs, "temperature": 0.4},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

@app.post("/retell-llm")
async def retell_llm(req: Request, authorization: Optional[str] = Header(default=None)):
    if LLM_SHARED_SECRET:
        if not authorization or not authorization.startswith("Bearer ") or authorization.split(" ",1)[1] != LLM_SHARED_SECRET:
            return JSONResponse({"error":"unauthorized"}, status_code=401)
    data = await req.json()
    msgs = [Msg(**m) for m in data.get("messages", [])]
    reply = oai(msgs)
    return JSONResponse({"content": reply, "action": None})

# --- Helpers ---
EMERGENCY = ["emergency","ambulance","can't breathe","cant breathe","chest pain","fell","fallen","bleeding","help now"]
def is_emergency(text: str) -> bool:
    t = (text or "").lower()
    return any(k in t for k in EMERGENCY)

def transcript_to_text(transcript: list) -> str:
    # Retell sends a list of utterances; condense recent turns for the LLM
    parts = []
    for u in transcript[-8:]:
        who = u.get("role") or u.get("speaker") or "user"
        content = u.get("content") or u.get("text") or ""
        parts.append(f"{who}: {content}")
    return "\n".join(parts)

async def ws_send_json(ws: WebSocket, payload: dict):
    await ws.send_text(json.dumps(payload))

# --- WebSocket for Retell Custom LLM ---
# Support BOTH patterns:
#   wss://your-app/llm-websocket/{call_id}
#   wss://your-app/{call_id}   (Retell may append /call_... directly)
async def _handle_llm_socket(ws: WebSocket, call_id: str):
    await ws.accept()
    # optional: send config so Retell may ping us
    await ws_send_json(ws, {"response_type":"config", "config":{"auto_reconnect": True, "call_details": False}})
    # optional: send empty first response so agent waits for user
    await ws_send_json(ws, {"response_type":"response","response_id":0,"content":"","content_complete":True})

    try:
        while True:
            msg = await ws.receive_text()
            data = json.loads(msg)
            itype = data.get("interaction_type")

            if itype == "ping_pong":
                # echo back ping to keepalive
                await ws_send_json(ws, {"response_type":"ping_pong","timestamp": data.get("timestamp")})
                continue

            if itype in ("response_required","reminder_required"):
                rid = data.get("response_id", 0)
                transcript = data.get("transcript", [])
                last_user = " ".join(
                    [u.get("content","") for u in transcript if (u.get("role")=="user" or u.get("speaker")=="user")][-3:]
                )

                # build a short prompt from transcript, ask OpenAI
                reply_text = oai([Msg(role="user", content=transcript_to_text(transcript))])

                # escalate if emergency or model asks
                resp = {"response_type":"response","response_id": rid,
                        "content": reply_text, "content_complete": True}
                if is_emergency(last_user) or "[[TRANSFER]]" in reply_text:
                    resp["transfer_number"] = ESCALATION_NUMBER
                    if "[[TRANSFER]]" not in reply_text:
                        resp["content"] = reply_text + "\n\nPlease hold while I connect you to a specialist."
                await ws_send_json(ws, resp)

            # ignore update_only / call_details for this simple demo

    except WebSocketDisconnect:
        return

@app.websocket("/llm-websocket/{call_id}")
async def ws_llm(ws: WebSocket, call_id: str):
    await _handle_llm_socket(ws, call_id)

@app.websocket("/{call_id}")
async def ws_llm_root(ws: WebSocket, call_id: str):
    # Handles the case where Retell connects to /call_... at the root
    await _handle_llm_socket(ws, call_id)

