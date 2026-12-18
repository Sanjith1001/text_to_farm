from langchain_core.runnables import RunnableConfig

from app.agent.state import AgentState
from app.services import form_service, memory_service, pond_service, reading_service

RECENT_READINGS = 8  # latest saved readings the agent can recall


def _same(a, b) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def sync_pending(pending: dict | None, drafts: list | None) -> dict | None:
    """The browser can answer questions itself (pond picker, editing values) and sends its drafts.
    Drop or move the stored question so we never ask about something already answered."""
    if not pending:
        return None
    drafts = [d or {} for d in (drafts or [])]
    idx = pending.get("entry", 0)
    if idx >= len(drafts):
        return None
    draft = drafts[idx]
    kind = pending.get("type")
    if kind == "clarify_value":
        left = draft.get("unassigned") or []
        if any(_same(u.get("value"), pending.get("value")) for u in left):
            return pending
        # Next unclear number: this pond first, then the other ponds.
        for i in [idx] + [i for i in range(len(drafts)) if i != idx]:
            left = drafts[i].get("unassigned") or []
            if left:
                return {**pending, "entry": i, "pond": (drafts[i].get("pond") or {}).get("value"),
                        "value": left[0].get("value"), "source": left[0].get("source")}
        return None
    if kind in ("confirm_pond", "choose_pond") and (draft.get("pond") or {}).get("status") == "ok":
        return None
    if kind == "fix_value" and ((draft.get("fields") or {}).get(pending.get("key")) or {}).get("edited"):
        return None  # fixed on the review card
    if kind == "choose_value" and ((draft.get("fields") or {}).get(pending.get("key")) or {}).get("value") not in (None, ""):
        return None  # picked on the review card
    return pending


async def entry_node(state: AgentState, config: RunnableConfig) -> dict:
    """Load this turn's context from the DB (incl. long-term memory) and reset per-turn fields."""
    db = config["configurable"]["db"]
    user_id = state["user_id"]
    ponds = await pond_service.list_ponds(db)
    forms = await form_service.get_form_definitions(db)
    last = await pond_service.get_last_pond(db, user_id)
    facts = await memory_service.list_facts(db, user_id)
    readings = await reading_service.list_readings(db, limit=RECENT_READINGS, user_id=user_id)

    return {
        "context": {
            "ponds": [{"name": p.name, "location": p.location} for p in ponds],
            "forms": forms,
            "last_pond": {"name": last.name, "location": last.location} if last else None,
            # Long-term memory (kept in farm.db, shared by all of this user's chats)
            "user_facts": [f.fact for f in facts],
            "recent_readings": [
                {"form": r["form"], "pond": r["pond"], "value": r["value"], "unit": r["unit"],
                 "time_slot": r["time_slot"], "depth": r["depth"], "saved_at": r["recorded_at"]}
                for r in readings
            ],
        },
        "memory_changes": None,
        "pending_question": sync_pending(state.get("pending_question"), state.get("drafts")),
        "dropped_numbers": False,
        "intent": None,
        "extraction": None,
        "nothing_extracted": False,
        "answered_numbers": [],
        "issues": [],
        "ready": False,
        "router_model": None,
        "responder_model": None,
        "final_response": None,
    }
