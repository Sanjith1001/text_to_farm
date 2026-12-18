from typing import Annotated, Optional, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    # --- Short-term memory (per session, kept by the checkpointer in memory.db) ---
    messages: Annotated[list, add_messages]   # recent chat, word for word (older turns get summarised)
    summary: str                              # running summary of the older turns that were trimmed

    user_id: int
    raw_input: str                            # current user message
    llm_provider: str                         # "groq" | "gemini"

    context: dict                             # loaded each turn from DB: ponds, forms, last pond,
                                              # + long-term memory: user_facts, recent_readings
    memory_changes: Optional[dict]            # facts remembered / forgotten this turn {"added", "removed"}
    intent: Optional[str]                     # set by classify node
    extraction: Optional[dict]                # raw LLM extraction for this turn
    drafts: list[dict]                        # one DO/Temperature draft PER POND (a message can cover several)
    pending_question: Optional[dict]          # {"type": "choose_form" | "confirm_pond" | "choose_pond" | "clarify_value"
                                              #  | "choose_value" (two values for one reading)
                                              #  | "fix_value" (send a reading again: out of range / missing),
                                              #  "entry": index in drafts, "pond": ..., ...}
    dropped_numbers: bool                     # the user said to leave an unclear number out
    nothing_extracted: bool                   # farm message, but no reading/pond could be read
    answered_numbers: list[dict]              # unclear numbers settled this turn: [{"value", "now": form | "left out"}]
    issues: list[str]                         # validation problems for the responder
    ready: bool                               # draft complete + valid -> review & Save

    router_model: Optional[str]
    responder_model: Optional[str]
    final_response: Optional[str]
