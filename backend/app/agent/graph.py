import aiosqlite
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from app.agent.nodes.classify import classify_node, route_after_classify
from app.agent.nodes.entry import entry_node
from app.agent.nodes.responder import responder_node
from app.agent.nodes.summarize import summarize_node
from app.agent.state import AgentState
from app.agent.tools.registry import TOOL_REGISTRY

#   START -> entry -> classify --(farm)--> extract_readings -> resolve_pond -> validate -> responder -> END
#                              \--(unrelated / other form)----------------------------> responder
#   responder -> summarize (folds old turns into a summary when the chat gets long) -> END

builder = StateGraph(AgentState)
builder.add_node("entry", entry_node)
builder.add_node("classify", classify_node)
builder.add_node("responder", responder_node)
builder.add_node("summarize", summarize_node)

tool_names = list(TOOL_REGISTRY.keys())
for name, tool in TOOL_REGISTRY.items():
    builder.add_node(name, tool["run"])

builder.add_edge(START, "entry")
builder.add_edge("entry", "classify")
builder.add_conditional_edges(
    "classify", route_after_classify,
    {tool_names[0]: tool_names[0], "responder": "responder"},
)
for a, b in zip(tool_names, tool_names[1:]):
    builder.add_edge(a, b)
builder.add_edge(tool_names[-1], "responder")
builder.add_edge("responder", "summarize")
builder.add_edge("summarize", END)

LAST_NODE = "summarize"

# Short-term memory. Starts in RAM (tests); the app switches to SQLite on startup so chats
# survive a backend restart.
graph = builder.compile(checkpointer=MemorySaver())

_conn: aiosqlite.Connection | None = None


async def open_persistent_memory(path: str) -> None:
    global _conn
    _conn = await aiosqlite.connect(path)
    saver = AsyncSqliteSaver(_conn)
    await saver.setup()
    graph.checkpointer = saver


async def close_persistent_memory() -> None:
    global _conn
    if _conn is not None:
        await _conn.close()
        _conn = None
