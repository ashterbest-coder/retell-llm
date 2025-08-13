
# Retell Custom LLM Starter (FastAPI)

Deploy this and plug it into a Retell **Custom LLM** agent.

## Deploy on Render (quick)
1) Create a GitHub repo and upload these files.
2) Render → New + → Web Service → connect repo.
3) Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT`
4) Environment Variables:
   - OPENAI_API_KEY = your key
   - OPENAI_MODEL = gpt-4o-mini
   - LLM_SHARED_SECRET = any long random string
   - ESCALATION_NUMBER = +15555550123
   - (optional) SYSTEM_PROMPT = your universal prompt
5) Deploy; your endpoint will be: `https://YOUR-APP.onrender.com/retell-llm`

## Local test
pip install -r requirements.txt
export OPENAI_API_KEY=sk-...; export LLM_SHARED_SECRET=mys3cret
uvicorn app:app --reload --port 8000

curl -X POST http://localhost:8000/retell-llm   -H "Authorization: Bearer mys3cret" -H "Content-Type: application/json"   -d '{"messages":[{"role":"user","content":"Hello"}]}'

## Wire into Retell
- Agent Type: Custom LLM
- Model Server URL: https://YOUR-APP.onrender.com/retell-llm
- Method: POST
- Header: Authorization: Bearer <LLM_SHARED_SECRET>
