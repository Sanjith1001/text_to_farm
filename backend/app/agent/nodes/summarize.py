"""Short-term memory housekeeping: keep the chat window small without forgetting.

Runs after the reply. When a session has more than `summarize_after_messages` messages, the older
ones are folded into a running summary (one cheap router-model call) and removed from the state;
the latest `history_keep_messages` stay word for word.
"""
import logging

from langchain_core.messages import RemoveMessage
from langchain_core.runnables import RunnableConfig

from app.agent import llm
from app.agent.prompts.summary_prompt import SUMMARY_SYSTEM_PROMPT
from app.agent.state import AgentState
from app.agent.utils import message_line
from app.config import settings

log = logging.getLogger("text_to_farm.memory")


async def summarize_node(state: AgentState, config: RunnableConfig) -> dict:
    messages = list(state.get("messages") or [])
    if len(messages) <= settings.summarize_after_messages:
        return {}

    old = messages[:-settings.history_keep_messages]
    user_prompt = (
        f"SUMMARY_SO_FAR:\n{state.get('summary') or '(none)'}\n\n"
        "OLDER_MESSAGES:\n" + "\n".join(message_line(m) for m in old)
    )
    try:
        text, _ = await llm.call_llm(
            SUMMARY_SYSTEM_PROMPT, user_prompt, state["llm_provider"], role="router", json_mode=False
        )
    except llm.LLMError as e:
        # The reply is already written; just try again next turn.
        log.warning("summary skipped: %s", e)
        return {}
    summary = text.strip()
    if not summary:
        return {}
    return {
        "summary": summary,
        "messages": [RemoveMessage(id=m.id) for m in old if getattr(m, "id", None)],
    }
