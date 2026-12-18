import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

# Use a throwaway DB - must be set before the app is imported.
_tmp = Path(tempfile.mkdtemp()) / "test_farm.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp.as_posix()}"
os.environ["MEMORY_DB_PATH"] = ""  # chat checkpoints stay in RAM during tests
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agent import llm  # noqa: E402
from app.agent.prompts.classify_prompt import CLASSIFY_SYSTEM_PROMPT  # noqa: E402
from app.agent.prompts.extraction_prompt import EXTRACTION_SYSTEM_PROMPT  # noqa: E402
from app.agent.prompts.summary_prompt import SUMMARY_SYSTEM_PROMPT  # noqa: E402
from app.seed import seed  # noqa: E402


def _out(item) -> str:
    return item if isinstance(item, str) else json.dumps(item)


class FakeLLM:
    """Scripted LLM: tests queue the JSON the classifier/extractor should return."""

    def __init__(self):
        self.classify: list[dict] = []
        self.extract: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self.prompts: list[tuple[str, str]] = []   # (system, user) of every call

    async def __call__(self, system_prompt, user_prompt, provider, role="router", json_mode=False):
        self.calls.append((provider, role))
        self.prompts.append((system_prompt, user_prompt))
        model = f"fake-{provider}-{role}"
        # A queued str is returned as-is (to test broken model output); anything else as JSON.
        if system_prompt == CLASSIFY_SYSTEM_PROMPT:
            return _out(self.classify.pop(0)), model
        if system_prompt == EXTRACTION_SYSTEM_PROMPT:
            return _out(self.extract.pop(0)), model
        if system_prompt == SUMMARY_SYSTEM_PROMPT:
            return "- Earlier turns summarised.", model
        return "fake reply", model


@pytest.fixture
async def db_seeded():
    await seed(reset=True)
    yield


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm, "call_llm", fake)
    return fake
