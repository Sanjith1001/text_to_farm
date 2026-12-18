import logging

from langchain_core.runnables import RunnableConfig

from app.agent import llm
from app.agent.prompts.classify_prompt import CLASSIFY_SYSTEM_PROMPT
from app.agent.state import AgentState
from app.agent.utils import dumps, memory_for_prompt, simplify_drafts
from app.services import memory_service

INTENTS = {"farm_entry", "answer_to_pending", "out_of_scope_form", "unrelated", "chat"}
FARM_INTENTS = {"farm_entry", "answer_to_pending"}

log = logging.getLogger("text_to_farm.memory")


def _str_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


async def classify_node(state: AgentState, config: RunnableConfig) -> dict:
    """Step 1: is this message farm data entry at all? (LLM decides)

    The same call also says what (if anything) to remember about the user long-term,
    so long-term memory costs no extra LLM request.
    """
    pending = state.get("pending_question")
    memory = memory_for_prompt(state)
    user_prompt = (
        f"PENDING_QUESTION: {dumps(pending) if pending else 'none'}\n"
        f"CURRENT_DRAFTS (one per pond): {dumps(simplify_drafts(state.get('drafts')))}\n"
        f"USER_FACTS (long-term memory): {dumps(memory['USER_FACTS'])}\n"
        f"EARLIER_IN_THIS_CHAT (summary): {memory['EARLIER_IN_THIS_CHAT'] or '(none)'}\n"
        "RECENT_CHAT:\n" + ("\n".join(memory["RECENT_CHAT"]) or "(none)") + "\n\n"
        f"CURRENT MESSAGE: {state.get('raw_input', '')}"
    )
    text, model = await llm.call_llm(
        CLASSIFY_SYSTEM_PROMPT, user_prompt, state["llm_provider"], role="router", json_mode=True
    )
    data = llm.parse_json(text)
    intent = data.get("intent")
    if intent not in INTENTS:
        intent = "unrelated"
    if intent == "answer_to_pending" and not pending:
        intent = "farm_entry"

    update: dict = {"intent": intent, "router_model": model}

    remember, forget = _str_list(data.get("remember")), _str_list(data.get("forget"))
    if remember or forget:
        db = config["configurable"]["db"]
        changes = await memory_service.apply_changes(db, state["user_id"], remember, forget)
        if changes["added"] or changes["removed"]:
            log.info("user=%s memory %s", state["user_id"], changes)
            facts = [f for f in state["context"].get("user_facts", []) if f not in changes["removed"]]
            update["context"] = {**state["context"], "user_facts": facts + changes["added"]}
            update["memory_changes"] = changes
    return update


def route_after_classify(state: AgentState) -> str:
    return "extract_readings" if state.get("intent") in FARM_INTENTS else "responder"
