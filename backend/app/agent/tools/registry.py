from typing import Any, Dict

from app.agent.tools import extract_readings, resolve_pond, validate

# Order matters: the graph runs these in sequence for farm-entry messages.
# Adding a form later = seed its form_field rows + (if needed) one tool file + one line here.
TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "extract_readings": {
        "run": extract_readings.run,
        "description": "LLM reads the message into DO / Temperature values and a pond (typo-tolerant)",
    },
    "resolve_pond": {
        "run": resolve_pond.run,
        "description": "Verify pond in DB, auto-fill location, suggest last pond, decide what to ask",
    },
    "validate": {
        "run": validate.run,
        "description": "Check required fields and valid ranges from the DB before review",
    },
}
