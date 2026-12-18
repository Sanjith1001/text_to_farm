# Text to Farm – AI Smart Input (DO & Temperature)

Farm staff type a pond reading the way they'd text it (`oxgen 6 pnd 3, temp 29`).
An LLM agent (LangGraph) understands it, fills the **DO** and/or **Temperature** form,
shows a review, and saves to SQLite when the user clicks **Save**.

No rule-based parsing: relevance, form detection, typos and pond names are all handled by
the LLM. Code only verifies ponds against the database and checks valid ranges before saving.

Full spec: [Overview1.md](Overview1.md)

## Stack

React + TypeScript + Vite · Redux Toolkit / RTK Query · FastAPI · async SQLAlchemy + SQLite ·
LangGraph · Groq (dev) and Gemini (test), switchable from a dropdown in the chat header.

## Run it

Requirements: Python 3.11+, Node.js 18+.

```bash
# 1. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # then paste your GROQ_API_KEY and GEMINI_API_KEY
python -m app.seed                # 4 dummy ponds (P1–P4), demo user, form definitions
python -m uvicorn app.main:app --reload --port 8000

# 2. Frontend (second terminal)
cd frontend
npm install
npm run dev                       # http://localhost:5173  (proxies /api -> :8000)
```

**Ports busy?** (e.g. the CRM project is running on 8000/5173)

```powershell
# backend
python -m uvicorn app.main:app --reload --port 8010
# frontend
$env:API_TARGET="http://localhost:8010"; $env:PORT="5180"; npm run dev
```

`python -m app.seed` resets the database (deletes saved readings). The server also creates and
seeds the DB automatically on first start if it doesn't exist.

## Tests

```bash
cd backend
python -m pytest          # 19 tests, LLM mocked - no API calls
```

## How it works

```
message → classify (LLM: farm entry? other form? unrelated?)
        → extract_readings (LLM: forms, values, pond - typo tolerant, given the real pond list)
        → resolve_pond (DB: pond exists? auto-fill location · no pond → suggest last pond · only pond → ask form)
        → validate (DB ranges: invalid / warning / missing)
        → responder (LLM: short reply)
Save button → server re-checks ranges → writes DO / Temperature rows + audit_log
Readings History ✎ Edit → PATCH /api/readings/{form}/{id} → same pond + range checks → update row + audit_log (before/after)
```

| Path | What it is |
|---|---|
| `backend/app/agent/graph.py` | LangGraph wiring |
| `backend/app/agent/prompts/` | classify / extraction / responder prompts |
| `backend/app/agent/llm.py` | Groq + Gemini behind one `call_llm()` |
| `backend/app/agent/validation.py` | range + required-field check (also used on Save) |
| `backend/app/seed.py` | ponds, demo user, form definitions and ranges |
| `frontend/src/components/chat/` | chat panel, provider dropdown, editable review card |
| `frontend/src/pages/HistoryPage.tsx` | saved readings, with inline edit (value + pond) |

## Free-tier limits (good to know when testing)

- **Groq** (`openai/gpt-oss-20b` + `openai/gpt-oss-120b`): fast (~2–6 s per message). Rapid
  bursts can hit the per-minute limit; replies then slow down while the SDK retries.
- **Groq 2**: same Groq models on a second key (`GROQ2_API_KEY`), so it has its own daily quota -
  switch to it in the dropdown when Groq's quota runs out.
- **Gemini** (`gemini-3.1-flash-lite`): ~5–10 s per message. Free tier has per-minute and
  per-day request caps; each chat message uses 3 requests. `gemini-3.5-flash` gives better
  quality but its free tier allows only ~20 requests/day. Model names are set in `backend/.env`.
- When a limit is hit, the chat shows a clear message and suggests switching provider.
