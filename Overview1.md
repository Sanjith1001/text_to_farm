# Build Spec: Text to Farm – AI Smart Input for Shrimp Farm Data Entry

## 1. Context

Farm staff log pond data through many separate forms. It is slow, so data arrives
late, partly filled, or not at all. In the field, staff already write short text
messages like:

```
DO 5 p3, temp 29
```

This project lets staff type that message into a chat. An **LLM agent** understands it,
fills the right form(s), shows a review, and saves to the database on one click.

**No rule-based parsing.** All understanding of the user's text (relevance, form
detection, typos, pond names, ambiguity) is done by the LLM. Code only does database
lookups and the final range check before save.

## 2. Scope (this version)

Only **two forms**:

| Form | Fields | Required |
|---|---|---|
| **DO** | `do_value` (mg/L), `pond_name`, `pond_location` | all |
| **Temperature** | `temperature` (°C), `pond_name`, `pond_location` | all |

- `pond_location` is **always auto-filled** from the pond master table once the pond is
  known. The user never types it.
- `pond_name` is needed for Temperature too, because it is how we find the location.
- Any other form (check tray, netting, feed, etc.) is **politely declined**:
  "Right now I can only log DO and Temperature."
- Required fields and valid ranges come from the database (`form_field` table), not
  from hard-coded logic, so more forms can be added later by seeding rows + one tool.

## 3. Tech Stack (same as `crm-log-interaction`, minus voice)

| Layer | Choice |
|---|---|
| Frontend | React + TypeScript + Vite |
| State | Redux Toolkit (slices) + RTK Query (GET endpoints) |
| Styling | Plain CSS (same look/structure as CRM: `globals.css`, `layout.css`, `pages.css`) |
| Realtime | Server-Sent Events (SSE) via `fetch` stream reader |
| Backend | Python 3.11+, FastAPI |
| DB | SQLite (`farm.db`) via async SQLAlchemy (`aiosqlite`) |
| Agent | LangGraph `StateGraph` + `MemorySaver` (thread_id = session_id) |
| LLM providers | **Groq** (development) and **Google Gemini** (testing), switchable from the UI |
| Tests | pytest + pytest-asyncio, LLM calls mocked |

Not used: voice input, rule-based parsing, fuzzy-matching libraries, Tailwind/shadcn,
localStorage mock API.

## 4. LLM Providers

- Two providers behind one function in `agent/llm.py`:
  `call_llm(system_prompt, user_prompt, provider, role, json_mode)`.
  - `provider`: `"groq"` | `"gemini"`
  - `role`: `"router"` (classification + extraction, small/fast model) or
    `"responder"` (user-facing reply, larger model)
- Groq via `groq` SDK (`AsyncGroq`), Gemini via `google-genai` SDK. Both in JSON mode
  for classification/extraction.
- Model names come from `.env` (never hard-coded).
- **Dropdown** in the chat panel header, beside the "AI Assistant" title:
  `Groq (dev)` (default) / `Gemini (test)`.
  - Stored in `uiSlice.llmProvider`, persisted in localStorage.
  - Sent as `llm_provider` with every request; applies from the next message.
  - Disabled while a reply is streaming.
  - Each agent reply shows a small tag: "via Groq · <model>" / "via Gemini · <model>".
- If the selected provider fails (missing key, rate limit, timeout), the chat shows a
  clear error ("Gemini unavailable – switch to Groq?"). **No silent fallback**, so test
  results never mix providers.
- Every saved reading and audit row stores `llm_provider` and `model_used`.

## 5. Conversation Flow

```
user message
   │
   ▼
[1] Classify (LLM) ──► unrelated ("the pond is good") ──► polite reply, no form
   │               ──► other form ("checktray 7")      ──► "Only DO and Temperature for now"
   │               ──► reply to a pending question      ──► continue that draft
   ▼
[2] Extract (LLM) – which form(s), values, pond; typo-tolerant
   │
   ▼
[3] Resolve
   ├─ only pond given, no reading      ──► ask "Is this for DO or Temperature?"
   ├─ reading given, no pond           ──► ask "Are you entering this for P3 (last pond used)?"
   ├─ pond given but not in pond list  ──► "No pond named 'P9' exists. Available: P1–P4"
   └─ pond found                       ──► auto-fill pond_location
   ▼
[4] Validate (code) – range check from form_field table
   │   invalid → flag ❌ with reason; warn range → ✅ + note; unclear → 🟡 with options
   ▼
[5] Show the draft as an editable review card in the chat
   ▼
[6] User clicks Save ──► range check again ──► write to DB + audit_log ──► "Saved ✅"
```

Rules for each step:

1. **Classify** – the LLM gets the message, the last few chat turns and any pending
   question, and returns one intent:
   `farm_entry` | `answer_to_pending` | `out_of_scope_form` | `unrelated`.
2. **Extract** – the LLM gets the form definitions (fields, units, ranges) and the
   **real pond list from the DB**, and returns JSON (see §7). It must understand
   spelling mistakes ("oxgen", "tempreture", "pnd 3") and say what it corrected.
3. **Both readings in one message** (e.g. `P2 DO 5 temp 29`) fill **both forms at once**
   and save together with one click.
4. **Only a pond name** (e.g. `P3`) – ask which form. The user's reply ("DO 5") continues
   the same draft through the session memory.
5. **No pond name** – suggest the user's last used pond and ask to confirm. The field is
   shown as 🔵 "Guessed: last pond used" until confirmed or changed.
6. **Pond not in list** – the LLM maps typos to a real pond from the list it was given;
   the backend then verifies the pond exists in the DB. If no match: "No pond named 'X'
   is present" + list of valid ponds. The pond is marked ❌ (values typed so far are kept)
   and the form cannot be saved until a valid pond is given.
7. **Ambiguous / improper values** – flagged with a reason, never silently accepted
   (e.g. "temp 45" → ❌ "Too hot for pond water, please re-check").
8. **Review** – once all required fields are filled, the chat shows a review message
   listing every value with **Save** / **Cancel** buttons. The chat input stays enabled so
   the user can still correct values by chat ("change DO to 6"); the review updates live.
9. **Manual edits** – the review card in the chat is editable: the user can change any value,
   pick the pond from a dropdown, remove a form or add the other one. The edited field turns ✅.
10. **Unclear numbers** – a number with no label or unit ("p3 9", "pond 2 - 28", "do 5 and 30")
   is never guessed. The assistant asks "What is 9 for P3 – DO or temperature?" (with DO /
   Temperature buttons). If the chosen form already has a different value, it asks which one is
   right instead of overwriting. "ignore it" drops the number.

## 6. Data Model (SQLite)

```
user            (id, name, last_pond_id FK NULL, created_at)
pond            (id, name UNIQUE, location, created_at)
form_field      (id, form, field_key, label, unit, required BOOL,
                 min_value, max_value, warn_low, warn_high)
do_reading      (id, pond_id FK, pond_location, do_value, recorded_at,
                 user_id FK, raw_text, llm_provider, model_used, created_at)
temperature_reading (id, pond_id FK, pond_location, temperature, recorded_at,
                 user_id FK, raw_text, llm_provider, model_used, created_at)
audit_log       (id, user_id, action, form, record_id, before JSON, after JSON,
                 llm_provider, model_used, created_at)
```

- `user.last_pond_id` is updated on every successful save (used in step 5).
- `form_field` seed (placeholders – replace with the farm's SOP values):

| form | field_key | unit | valid range | warn range |
|---|---|---|---|---|
| DO | do_value | mg/L | 0–20 | <3 or >12 |
| Temperature | temperature | °C | 18–36 | <26 or >32 (shrimp optimum 26–32 °C) |

- Seed: demo user "Test User" (last pond P3) and 4 dummy ponds:
  P1 North Block - Row A, P2 North Block - Row B, P3 East Block - Row A, P4 East Block - Row B
  (replace with the real list).

## 7. LangGraph Agent

### 7.1 State (`agent/state.py`)

```python
class AgentState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    user_id: str
    raw_input: str
    llm_provider: Literal["groq", "gemini"]
    intent: Optional[str]              # set by classify node
    draft: Optional[dict]              # current DO/Temperature draft (see 7.3)
    pending_question: Optional[dict]   # {"type": "choose_form" | "confirm_pond", ...}
    pending_confirmation: Optional[dict]  # review waiting for Save/Cancel
    tool_calls_made: list[dict]
    final_response: Optional[str]
    model_used: Optional[str]
```

### 7.2 Graph (`agent/graph.py`)

```
START → entry → classify
  classify ─(farm_entry | answer_to_pending)─► extract_readings → resolve_pond → validate → responder
  classify ─(out_of_scope_form | unrelated)──► responder
responder → END
```

- Same pattern as CRM: nodes registered from a tool registry, conditional edge on
  `state["intent"]`, every path ends in `responder`.
- `save_readings` is **not** reached by chat text; it runs only from the Save button
  (`POST /api/agent/save`) using the stored `pending_confirmation`.

### 7.3 Draft / extraction schema

```json
{
  "forms": ["DO", "Temperature"],
  "pond": { "value": "P3", "status": "ok|guessed|invalid", "message": "Corrected from 'pnd 3'" },
  "fields": [
    { "form": "DO", "key": "do_value", "value": 5, "unit": "mg/L",
      "status": "ok|guessed|ambiguous|invalid", "message": "", "options": [],
      "source": "DO 5" }
  ],
  "corrections": ["oxgen → oxygen"],
  "unparsed": "any text not understood"
}
```

### 7.4 Prompts (`agent/prompts/`)

- `classify_prompt.py` – intents in §7.1 with examples ("the pond is good" → unrelated;
  "checktray leftovers 7" → out_of_scope_form).
- `extraction_prompt.py` – form definitions + pond list + last pond + pending question
  are injected at runtime from the DB; output must match §7.3.
- `responder_prompt.py` – short, friendly, no IDs; asks the pending question or shows
  the review list.

## 8. Backend API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/agent/invoke` | `{session_id, raw_input, llm_provider}` → SSE stream |
| POST | `/api/agent/save` | `{session_id}` → range check, save draft, audit log |
| POST | `/api/agent/cancel` | `{session_id}` → discard draft |
| GET | `/api/ponds` | pond list (name + location) |
| GET | `/api/forms` | form definitions from `form_field` |
| GET | `/api/readings` | saved DO + Temperature readings (history page) |

SSE events (same as CRM, plus `draft`):
`status`, `tool_start`, `tool_end`, `draft` (live form fill), `token`, `final`
(`final` carries `tool_calls`, `pending_question`, `pending_confirmation`,
`llm_provider`, `model_used`).

## 9. Frontend (CRM template)

- **Layout**: `AppShell` + `Sidebar` (Log Reading / History) + `TopBar` (user name).
- **Log Reading page**: chat only, in one centred column (no separate form panel).
  - The draft appears in the chat as an **editable review card** (`ReviewMessage`): pond
    dropdown, number inputs with status icons ✅ 🔵 🟡 ❌ ⚪, notes and warnings, `Use N`
    chips for suggested values, remove / add form, and **Save** / **Cancel**.
    `pond_location` is read-only (auto-filled).
  - **Chat panel** (`ChatPanel`): header "🤖 AI Assistant" + provider dropdown;
    message bubbles with `ToolCallBadge`; review message with **Save** / **Cancel**
    buttons; input disabled while streaming or awaiting confirmation. Welcome screen
    with example messages.
- **History page**: table of saved readings (pond, location, value, time, provider).
- **Redux**: `chatSlice` (messages, sessionId, streaming, pending question/confirmation),
  `draftSlice` (current form values + statuses), `uiSlice` (llmProvider, toasts).
- Layout works on laptop and mobile (375 px – forms stack above chat).

## 10. Test Cases

Unit tests mock the LLM; run the same messages manually with Groq and with Gemini.

| Input | Expected |
|---|---|
| `the pond is good` | No form; polite reply listing what can be logged |
| `checktray leftovers 7` | Declined: only DO and Temperature supported |
| `P2 do 4.8` | DO: 4.8 ✅, pond P2 ✅, location auto-filled → review |
| `oxgen 6 pnd 3` | Typos fixed (shown); DO 6, P3 → review |
| `DO 5` | Asks "Are you entering this for P3 (last pond used)?"; pond 🔵 until confirmed |
| `P3` → reply `temp 29` | Asks DO or Temperature; after reply fills Temperature 29 °C |
| `P2 DO 5 temp 29` | Both forms filled at once; one Save saves both |
| `P15 do 5` | "No pond named 'P15' is present" + valid pond list; pond ❌, Save disabled |
| `temp 45 p1` | Temperature ❌ "Too hot for pond water"; Save disabled |
| `DO 2 p4` | ✅ with warning "Low oxygen" |
| Save clicked | Range check passes → rows in DB + audit_log, `last_pond_id` updated |
| Switch dropdown to Gemini | Next reply tagged "via Gemini"; saved row has `llm_provider = gemini` |

## 11. Folder Structure

```
text-to-farm/
├── README.md
├── .gitignore                   # includes .env, farm.db
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py  config.py  deps.py  seed.py
│   │   ├── api/ routes_agent.py  routes_ponds.py  routes_readings.py
│   │   ├── agent/
│   │   │   ├── state.py  graph.py  llm.py
│   │   │   ├── nodes/ entry.py  classify.py  responder.py
│   │   │   ├── tools/ extract_readings.py  resolve_pond.py  validate.py
│   │   │   │          save_readings.py  registry.py
│   │   │   └── prompts/ classify_prompt.py  extraction_prompt.py  responder_prompt.py
│   │   ├── models/ user.py  pond.py  form_field.py  readings.py  audit_log.py
│   │   ├── schemas/ agent.py  readings.py
│   │   └── services/ pond_service.py  reading_service.py  audit_service.py
│   └── tests/ test_flow.py  test_validate.py  test_api.py
└── frontend/
    ├── package.json  vite.config.ts  index.html
    └── src/
        ├── App.tsx  main.tsx
        ├── styles/ globals.css  theme.ts
        ├── store/ store.ts  slices/{chat,draft,ui}Slice.ts  api/agentApi.ts
        ├── hooks/ useAgentStream.ts
        ├── pages/ LogReadingPage.tsx  HistoryPage.tsx  pages.css
        └── components/
            ├── layout/ AppShell.tsx  Sidebar.tsx  TopBar.tsx  layout.css
            ├── chat/ ChatPanel.tsx  MessageBubble.tsx  ToolCallBadge.tsx
            │         ProviderDropdown.tsx  ReviewMessage.tsx  AgentTypingIndicator.tsx
            └── common/ Button.tsx  Select.tsx  Toast.tsx
```

## 12. Setup

`backend/.env` (copy from `.env.example`; never commit):

```
DATABASE_URL=sqlite+aiosqlite:///./farm.db
GROQ_API_KEY=
GROQ_MODEL_ROUTER=openai/gpt-oss-20b
GROQ_MODEL_RESPONDER=openai/gpt-oss-120b
GEMINI_API_KEY=
GEMINI_MODEL_ROUTER=gemini-3.1-flash-lite   # gemini-3.5-flash is better but free tier = ~20 req/day
GEMINI_MODEL_RESPONDER=gemini-3.1-flash-lite
DEFAULT_LLM_PROVIDER=groq
```

Run:

```bash
# backend
cd backend
pip install -r requirements.txt
python -m app.seed
python -m uvicorn app.main:app --reload      # http://localhost:8000

# frontend
cd frontend
npm install
npm run dev                                  # http://localhost:5173 (proxies /api → 8000)
```

If 8000/5173 are busy: run uvicorn with `--port 8010` and start the frontend with
`API_TARGET=http://localhost:8010` and `PORT=5180` (see README).

`requirements.txt`: fastapi, uvicorn[standard], sqlalchemy[asyncio], aiosqlite, pydantic-settings,
langgraph, groq, google-genai, pytest, pytest-asyncio, httpx.

### Needed from the farm side

1. Groq API key – console.groq.com → API Keys → Create API Key.
2. Gemini API key – aistudio.google.com → Get API key → Create API key.
3. Pond list with each pond's location.
4. Real SOP ranges for DO and Temperature (placeholders used until then).
5. Python 3.11+ and Node.js 18+ on the demo laptop.

## 13. Acceptance Criteria

- [ ] Unrelated messages never fill a form
- [ ] Other forms (check tray, etc.) are declined
- [ ] Typos in field names and pond names are understood and the correction is shown
- [ ] Only-pond message asks which form; the reply continues the same draft
- [ ] Missing pond suggests the last used pond and asks to confirm
- [ ] Unknown pond shows "no pond named X" and is never saved
- [ ] Pond location is always auto-filled from the pond table
- [ ] DO + Temperature in one message fill both forms and save with one click
- [ ] No value outside its valid range can be saved (checked again on the server)
- [ ] Review message shown before every save; Save writes to DB + audit log
- [ ] Provider dropdown switches between Groq and Gemini; each reply and saved row shows which was used
- [ ] No rule-based parsing anywhere in the code
- [ ] Works on laptop and mobile view (375 px)

## 14. Out of Scope (later)

- Forms other than DO and Temperature (Check Tray, Netting, Feed Plan)
- Voice input
- Login / multiple users (single demo user, like the CRM project)
- Multiple languages (Telugu/Hindi)
- Deployment / hosting
