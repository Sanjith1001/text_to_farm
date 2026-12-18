from langchain_core.runnables import RunnableConfig

from app.agent import llm
from app.agent.prompts.extraction_prompt import EXTRACTION_SYSTEM_PROMPT
from app.agent.state import AgentState
from app.agent.utils import dumps, forms_for_prompt, memory_for_prompt, simplify_drafts


async def run(state: AgentState, config: RunnableConfig) -> dict:
    """Step 2: LLM reads the message (typos, abbreviations, pond names) into a structured draft."""
    ctx = state["context"]
    payload = {
        "FORMS": forms_for_prompt(ctx["forms"]),
        "POND_LIST": ctx["ponds"],
        "CURRENT_DRAFTS": simplify_drafts(state.get("drafts")),
        "PENDING_QUESTION": state.get("pending_question"),
        **memory_for_prompt(state),   # short-term (summary + recent chat) and long-term memory
        "MESSAGE": state.get("raw_input", ""),
    }
    text, model = await llm.call_llm(
        EXTRACTION_SYSTEM_PROMPT, dumps(payload), state["llm_provider"], role="router", json_mode=True
    )
    return {"extraction": llm.parse_json(text), "router_model": model}
