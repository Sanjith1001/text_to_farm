"""Small helpers shared by nodes (formatting context for prompts - no text parsing)."""
import json

from app.config import settings


def message_line(m) -> str:
    if hasattr(m, "type"):
        role, content = m.type, getattr(m, "content", "")
    elif isinstance(m, dict):
        role, content = m.get("role", "user"), m.get("content", "")
    else:
        role, content = "user", str(m)
    role = "Staff" if role in ("human", "user") else "Assistant"
    return f"{role}: {content}"


def recent_history(messages: list, limit: int | None = None, skip_last: bool = True) -> list[str]:
    limit = limit or settings.history_keep_messages
    msgs = list(messages or [])
    if skip_last and msgs:
        msgs = msgs[:-1]  # the last one is the current user message
    return [message_line(m) for m in msgs[-limit:]]


def memory_for_prompt(state: dict) -> dict:
    """Everything the agent remembers, ready to drop into a prompt.

    Short-term: summary of older turns in this chat + the recent turns word for word.
    Long-term:  facts about this user from earlier chats + their latest saved readings.
    """
    ctx = state.get("context") or {}
    return {
        "EARLIER_IN_THIS_CHAT": state.get("summary") or None,
        "RECENT_CHAT": recent_history(state.get("messages", [])),
        "USER_FACTS": ctx.get("user_facts") or [],
        "SAVED_READINGS": ctx.get("recent_readings") or [],
    }


def forms_for_prompt(form_defs: dict) -> dict:
    out = {}
    for name, fd in form_defs.items():
        out[name] = {
            "label": fd["label"],
            "fields": [
                {"key": f["key"], "label": f["label"], "unit": f["unit"], "valid_range": [f["min"], f["max"]]}
                for f in fd["fields"] if f["kind"] == "number"
            ],
            "choice_fields": [
                {"key": f["key"], "label": f["label"], "choices": f.get("options") or [], "required": f["required"]}
                for f in fd["fields"] if f["kind"] == "choice"
            ],
            "also_needs": "pond name (pond location is filled automatically)",
        }
    return out


def simplify_draft(draft: dict | None) -> dict | None:
    if not draft or (not draft.get("forms") and not (draft.get("pond") or {}).get("value")
                     and not draft.get("unassigned")):
        return None
    pond = draft.get("pond") or {}
    return {
        "forms": draft.get("forms", []),
        "unlabeled_numbers": draft.get("unassigned") or [],
        "pond": {"name": pond.get("value"), "status": pond.get("status"), "edited": bool(pond.get("edited"))},
        "values": {
            k: {"value": f.get("value"), "status": f.get("status"), "edited": bool(f.get("edited")),
                "label": f.get("label")}
            for k, f in (draft.get("fields") or {}).items()
        },
    }


def simplify_drafts(drafts: list | None) -> list[dict]:
    """All ponds in progress, in order. "id" = index; the LLM echoes it back on each entry so
    its answer is matched to the right pond even if it reorders or leaves out pond names."""
    return [{"id": i, **(simplify_draft(d) or {"pond": None, "forms": []})}
            for i, d in enumerate(d for d in drafts or [] if d)]


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, default=str)
