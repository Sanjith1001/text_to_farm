import copy

from langchain_core.runnables import RunnableConfig

from app.agent.confidence import score_draft
from app.agent.state import AgentState
from app.agent.validation import INVALID, MISSING, number_fields, validate_draft


def _fix_value_question(drafts: list[dict], forms: dict) -> dict | None:
    """First reading the user must send again (out of range / missing), as a pending question,
    so a bare reply like "25" is read as the answer for that pond and reading."""
    for i, d in enumerate(drafts):
        if (d.get("pond") or {}).get("status") != "ok":
            continue
        for form in d.get("forms") or []:
            for fdef in number_fields(forms[form]):
                f = (d.get("fields") or {}).get(fdef["key"]) or {}
                if f.get("status") in (INVALID, MISSING):
                    return {"type": "fix_value", "entry": i, "pond": d["pond"]["value"], "form": form,
                            "key": fdef["key"], "value": f.get("value"), "message": f.get("message")}
    return None


async def run(state: AgentState, config: RunnableConfig) -> dict:
    """Step 4: range + completeness check against the form definitions in the DB, per pond,
    then the confidence score (high / medium / low) that decides how the UI asks."""
    forms = state["context"]["forms"]
    drafts = copy.deepcopy(state.get("drafts") or [])
    many = len(drafts) > 1
    issues: list[str] = []
    ready = bool(drafts)
    for i, d in enumerate(drafts):
        d, own_issues, own_ready = validate_draft(d, forms)
        drafts[i] = score_draft(d, forms)
        pond = (d.get("pond") or {}).get("value") or "No pond"
        issues += [f"{pond} - {x}" if many else x for x in own_issues]
        ready = ready and own_ready
    update: dict = {"drafts": drafts, "issues": issues}
    pending = state.get("pending_question")
    if not pending:
        pending = _fix_value_question(drafts, forms)
        if pending:
            update["pending_question"] = pending
    update["ready"] = ready and not pending
    return update
