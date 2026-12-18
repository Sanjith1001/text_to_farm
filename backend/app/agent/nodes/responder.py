from langchain_core.runnables import RunnableConfig

from app.agent import llm
from app.agent.confidence import overall_tier, to_confirm_all
from app.agent.prompts.responder_prompt import RESPONDER_SYSTEM_PROMPT
from app.agent.state import AgentState
from app.agent.utils import dumps, memory_for_prompt


def _draft_summary(draft: dict | None) -> dict | None:
    if not draft:
        return None
    pond = draft.get("pond") or {}
    return {
        "forms": draft.get("forms", []),
        "pond": pond.get("value"),
        "pond_location": pond.get("location"),
        "pond_status": pond.get("status"),
        "unlabeled_numbers": draft.get("unassigned") or [],
        "values": {
            k: {"value": f.get("value"), "unit": f.get("unit"), "status": f.get("status"),
                "message": f.get("message"), "warning": f.get("warning"), "options": f.get("options")}
            for k, f in (draft.get("fields") or {}).items()
        },
    }


async def responder_node(state: AgentState, config: RunnableConfig) -> dict:
    intent = state.get("intent")
    extraction = state.get("extraction") or {}
    drafts = [d for d in state.get("drafts") or [] if d]
    memory = memory_for_prompt(state)
    situation: dict = {
        "intent": intent,
        "user_message": state.get("raw_input", ""),
        # Memory: what was said earlier in this chat + what we know from earlier chats.
        "earlier_in_this_chat": memory["EARLIER_IN_THIS_CHAT"],
        "recent_chat": memory["RECENT_CHAT"],
        "user_facts": memory["USER_FACTS"],
        "saved_readings": memory["SAVED_READINGS"],
        "memory_changes": state.get("memory_changes"),
    }

    if intent in ("farm_entry", "answer_to_pending"):
        pending = state.get("pending_question")
        # Unclear numbers, asked one at a time: the pond being asked about first, then the others.
        order = sorted(range(len(drafts)), key=lambda i: i != (pending or {}).get("entry", 0))
        unclear = [{"value": u.get("value"), "pond": (drafts[i].get("pond") or {}).get("value")}
                   for i in order for u in drafts[i].get("unassigned") or []]
        # What the user's reply just settled, as an exact sentence built in code (the LLM used
        # to mix up the answered number with the next one it asks about).
        parts = []
        for a in state.get("answered_numbers") or []:
            where = f" for **{a['pond']}**" if len(drafts) > 1 and a.get("pond") else ""
            what = "left out" if a.get("now") == "left out" else f"{a.get('now')}"
            parts.append(f"**{a['value']}**{where} is {what}")
        confirm_line = f"Got it: {'; '.join(parts)}." if parts else None
        situation.update({
            # Exact sentence about what the user's reply just settled - built in code.
            "confirm_line": confirm_line,
            "pending_question": pending,
            "ready": state.get("ready", False),
            # Unclear numbers are asked one at a time (unclear_number_now), not listed as issues.
            "issues": [i for i in state.get("issues", []) if "Unclear number" not in str(i)],
            "answered_this_message": state.get("answered_numbers") or [],
            # Computed in code (app/agent/confidence.py): high / medium / low + what to confirm.
            "confidence": {
                "tier": overall_tier(drafts),
                "to_confirm": to_confirm_all(drafts),
            },
            "unclear_number_now": unclear[0] if unclear else None,
            "unclear_numbers_next": unclear[1:],
            "corrections_this_message": extraction.get("corrections") or [],
            "out_of_scope": extraction.get("out_of_scope") or [],
            "nothing_extracted": state.get("nothing_extracted", False),
            "user_dropped_unclear_number": bool(state.get("dropped_numbers")),
            # One entry per pond (a message can cover several ponds).
            "pond_count": len(drafts),
            "drafts": [_draft_summary(d) for d in drafts],
            # The pond was filled from the user's last pond, not from anything they typed.
            "pond_guessed": any((d.get("pond") or {}).get("status") == "guessed" for d in drafts),
        })
        if pending and pending.get("type") == "choose_pond":
            situation["valid_ponds"] = [p["name"] for p in state["context"]["ponds"]]
    else:
        situation["draft_in_progress"] = any(d.get("forms") for d in drafts)

    text, model = await llm.call_llm(
        RESPONDER_SYSTEM_PROMPT, f"SITUATION:\n{dumps(situation)}",
        state["llm_provider"], role="responder", json_mode=False,
    )
    text = text.strip() or "Sorry, I couldn't write a reply. Please try again."
    return {
        "final_response": text,
        "responder_model": model,
        "messages": [{"role": "assistant", "content": text}],
    }
