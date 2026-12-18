"""Short-term (per chat) and long-term (per user) memory, with a scripted LLM."""
from httpx import ASGITransport, AsyncClient

from app.agent.prompts.classify_prompt import CLASSIFY_SYSTEM_PROMPT
from app.agent.prompts.extraction_prompt import EXTRACTION_SYSTEM_PROMPT
from app.agent.prompts.responder_prompt import RESPONDER_SYSTEM_PROMPT
from app.config import settings
from app.deps import async_session_maker
from app.main import app
from app.services import memory_service
from tests.test_flow import Session, ext


def prompts_for(fake, system):
    return [u for s, u in fake.prompts if s == system]


async def test_responder_sees_earlier_messages(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "chat"}, {"intent": "chat"}]
    s = Session()
    await s.send("hi, I'm checking P3 today")
    await s.send("what did I say?")
    last_reply_prompt = prompts_for(fake_llm, RESPONDER_SYSTEM_PROMPT)[-1]
    assert "hi, I'm checking P3 today" in last_reply_prompt
    assert "Assistant: fake reply" in last_reply_prompt


async def test_follow_up_extraction_sees_previous_turn(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], "P3", "P3", do_value=5.2), ext(["DO"], "P2", "P2", do_value=5.2)]
    s = Session()
    await s.send("P3 do 5.2")
    await s.send("same for P2")
    assert "P3 do 5.2" in prompts_for(fake_llm, EXTRACTION_SYSTEM_PROMPT)[-1]


async def test_long_chat_is_summarised_not_forgotten(db_seeded, fake_llm):
    s = Session()
    turns = settings.summarize_after_messages // 2 + 1   # 2 messages per turn -> crosses the limit
    fake_llm.classify = [{"intent": "chat"}] * turns
    state = None
    for i in range(turns):
        state = await s.send(f"message {i}")
    assert state["summary"] == "- Earlier turns summarised."
    assert len(state["messages"]) == settings.history_keep_messages
    # Next turn: the summary is in the prompts, the trimmed message isn't repeated word for word.
    fake_llm.classify = [{"intent": "chat"}]
    await s.send("still there?")
    prompt = prompts_for(fake_llm, RESPONDER_SYSTEM_PROMPT)[-1]
    assert "Earlier turns summarised" in prompt and "message 0" not in prompt


async def test_long_term_fact_is_remembered_across_sessions(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "chat", "remember": ["Calls P3 the big pond"]}]
    state = await Session().send("remember P3 is the big pond")
    assert state["memory_changes"]["added"] == ["Calls P3 the big pond"]

    # A brand-new chat still knows it.
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], "big pond", "P3", do_value=6)]
    await Session().send("big pond do 6")
    assert "Calls P3 the big pond" in prompts_for(fake_llm, EXTRACTION_SYSTEM_PROMPT)[-1]
    assert "Calls P3 the big pond" in prompts_for(fake_llm, CLASSIFY_SYSTEM_PROMPT)[-1]


async def test_duplicate_facts_skipped_and_forget_works(db_seeded, fake_llm):
    fake_llm.classify = [
        {"intent": "chat", "remember": ["Name is Ravi"]},
        {"intent": "chat", "remember": ["name is ravi."]},
        {"intent": "chat", "forget": ["Name is Ravi"], "remember": ["Name is Ravi Kumar"]},
    ]
    s = Session()
    await s.send("I'm Ravi")
    second = await s.send("my name is ravi")
    assert second.get("memory_changes") is None
    third = await s.send("actually it's Ravi Kumar")
    assert third["memory_changes"] == {"added": ["Name is Ravi Kumar"], "removed": ["Name is Ravi"]}
    async with async_session_maker() as db:
        assert [f.fact for f in await memory_service.list_facts(db, 1)] == ["Name is Ravi Kumar"]


async def test_saved_readings_are_recalled(db_seeded, fake_llm):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        fake_llm.classify = [{"intent": "farm_entry"}]
        fake_llm.extract = [ext(["DO"], "P4", "P4", do_value=5.5)]
        s = Session()
        await s.send("P4 do 5.5")
        r = await client.post("/api/agent/save", json={"session_id": s.id, "draft": s.draft})
        assert r.status_code == 200, r.text

    fake_llm.classify = [{"intent": "chat"}]
    await Session().send("what DO did I give for P4?")
    prompt = prompts_for(fake_llm, RESPONDER_SYSTEM_PROMPT)[-1]
    assert '"pond": "P4"' in prompt and "5.5" in prompt


async def test_memory_api(db_seeded):
    async with async_session_maker() as db:
        await memory_service.apply_changes(db, 1, ["Name is Ravi", "Calls P3 the big pond"], [])
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        facts = (await client.get("/api/memory")).json()
        assert [f["fact"] for f in facts] == ["Name is Ravi", "Calls P3 the big pond"]
        assert (await client.delete(f"/api/memory/{facts[0]['id']}")).status_code == 200
        assert [f["fact"] for f in (await client.get("/api/memory")).json()] == ["Calls P3 the big pond"]
        assert (await client.delete("/api/memory")).status_code == 200
        assert (await client.get("/api/memory")).json() == []
