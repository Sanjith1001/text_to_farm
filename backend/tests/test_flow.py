"""Graph flow tests with a scripted LLM (no API calls)."""
import uuid

from app.agent.graph import graph
from app.deps import async_session_maker


def ext(forms=(), mentioned=None, matched=None, confirmed=False, note=None, **values):
    return {
        "forms": list(forms),
        "pond": {"mentioned_text": mentioned, "matched_name": matched,
                 "user_confirmed_suggestion": confirmed, "note": note},
        "values": {k: (None if v is None else {"value": v, "status": "ok"}) for k, v in values.items()},
        "corrections": [], "out_of_scope": [], "unparsed": "",
    }


class Session:
    def __init__(self, provider="groq"):
        self.id = str(uuid.uuid4())
        self.provider = provider
        self.drafts = []

    async def send(self, text):
        async with async_session_maker() as db:
            state = await graph.ainvoke(
                {"messages": [{"role": "user", "content": text}], "raw_input": text,
                 "llm_provider": self.provider, "user_id": 1, "drafts": self.drafts},
                {"configurable": {"thread_id": self.id, "db": db}},
            )
        self.drafts = state.get("drafts") or []
        return state

    @property
    def draft(self):
        return self.drafts[0] if self.drafts else None


async def test_greeting_is_chat_and_fills_nothing(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "chat"}]
    state = await Session().send("Hello")
    assert state["intent"] == "chat"
    assert not state.get("drafts")
    assert fake_llm.calls == [("groq", "router"), ("groq", "responder")]  # no extraction call


async def test_unrelated_message_fills_nothing(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "unrelated"}]
    state = await Session().send("the pond is good")
    assert state["intent"] == "unrelated"
    assert not state.get("drafts")
    assert fake_llm.calls == [("groq", "router"), ("groq", "responder")]  # no extraction call


async def test_other_form_declined(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "out_of_scope_form"}]
    state = await Session().send("checktray leftovers 7")
    assert state["intent"] == "out_of_scope_form" and not state.get("drafts")


async def test_clean_do_entry_autofills_location(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], "P2", "P2", do_value=4.8)]
    state = await Session().send("P2 do 4.8")
    pond = state["drafts"][0]["pond"]
    assert state["ready"] is True
    assert pond == {**pond, "value": "P2", "status": "ok", "location": "North Block - Row B"}


async def test_missing_pond_suggests_last_pond_then_confirm(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [ext(["DO"], do_value=5), ext(["DO"], matched="P3", confirmed=True, do_value=5)]
    state = await s.send("DO 5")
    assert state["drafts"][0]["pond"]["status"] == "guessed" and state["drafts"][0]["pond"]["value"] == "P3"
    assert state["pending_question"] == {"type": "confirm_pond", "pond": "P3", "entry": 0}
    assert state["ready"] is False
    state = await s.send("yes")
    assert state["drafts"][0]["pond"]["status"] == "ok" and state["ready"] is True
    assert state["pending_question"] is None


async def test_only_pond_asks_which_form(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [ext([], "P3", "P3"), ext(["Temperature"], temperature=29)]
    state = await s.send("P3")
    assert state["pending_question"] == {"type": "choose_form", "pond": "P3", "entry": 0}
    state = await s.send("temp 29")
    assert state["drafts"][0]["forms"] == ["Temperature"]
    assert state["drafts"][0]["pond"]["value"] == "P3"  # carried over from the previous turn
    assert state["ready"] is True


async def test_bare_number_asks_what_it_is_then_fills(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    first = ext([], "p3", "P3")
    first["unlabeled_numbers"] = [{"value": 19, "source": "19"}]
    fake_llm.extract = [first, ext(["DO"], do_value=19)]

    state = await s.send("p3 19")
    assert state["pending_question"] == {"type": "clarify_value", "value": 19, "source": "19", "pond": "P3", "entry": 0}
    assert state["drafts"][0]["forms"] == [] and state["drafts"][0]["unassigned"] == [{"value": 19, "source": "19"}]
    assert state["ready"] is False
    assert any("Unclear number: 19" in i for i in state["issues"])

    state = await s.send("DO")
    assert state["drafts"][0]["forms"] == ["DO"]
    assert state["drafts"][0]["fields"]["do_value"]["value"] == 19
    assert state["drafts"][0]["unassigned"] == []
    assert state["drafts"][0]["pond"]["value"] == "P3"
    assert state["pending_question"] is None and state["ready"] is True


async def test_clarify_answer_with_empty_value_uses_asked_number(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    first = ext([], "pond 2", "P2")
    first["unlabeled_numbers"] = [{"value": 19.5, "source": "19.5"}]
    second = ext(["Temperature"], temperature=None)  # LLM chose the form but left the value empty
    second["unlabeled_numbers"] = [{"value": 19.5, "source": "19.5"}]
    fake_llm.extract = [first, second]
    await s.send("pond 2 - 19.5")
    state = await s.send("temp")
    assert state["drafts"][0]["fields"]["temperature"]["value"] == 19.5
    assert state["drafts"][0]["unassigned"] == [] and state["ready"] is True


async def test_clarify_to_already_filled_form_asks_which_value(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    first = ext(["DO"], "p3", "P3", do_value=5.6)
    first["unlabeled_numbers"] = [{"value": 19, "source": "19"}]
    fake_llm.extract = [first, ext(["DO"], do_value=19)]  # LLM overwrote 5.6 with 19
    await s.send("p3 do 5.6 19")
    state = await s.send("do")
    f = state["drafts"][0]["fields"]["do_value"]
    assert f["status"] == "ambiguous" and f["value"] is None and f["options"] == [5.6, 19]
    assert state["ready"] is False


async def test_two_bare_numbers_answered_one_by_one(db_seeded, fake_llm):
    """"p3 19 and 18.5" -> DO -> Temperature: no repeated question, and "Temperature" is not a pond."""
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}, {"intent": "answer_to_pending"}]
    first = ext([], "p3", "P3")
    first["unlabeled_numbers"] = [{"value": 19, "source": "19"}, {"value": 18.5, "source": "18.5"}]
    second = ext(["DO"], do_value=19)
    second["unlabeled_numbers"] = [{"value": 18.5, "source": "18.5"}]
    # Real LLM mistakes: kept 18.5 as unlabeled after filling it, dropped DO, and took "Temperature" as a pond.
    third = ext(["Temperature"], mentioned="Temperature", temperature=18.5)
    third["unlabeled_numbers"] = [{"value": 18.5, "source": "18.5"}]
    fake_llm.extract = [first, second, third]

    state = await s.send("p3 19 and 18.5")
    assert state["pending_question"]["value"] == 19
    state = await s.send("DO")
    assert state["pending_question"]["value"] == 18.5
    assert state["answered_numbers"] == [{"value": 19, "now": "DO", "pond": "P3"}]  # reply confirms 19, asks about 18.5
    state = await s.send("Temperature")
    assert state["answered_numbers"] == [{"value": 18.5, "now": "Temperature", "pond": "P3"}]
    d = state["drafts"][0]
    assert d["pond"]["value"] == "P3" and d["pond"]["status"] == "ok"
    assert d["forms"] == ["DO", "Temperature"]
    assert d["fields"]["do_value"]["value"] == 19 and d["fields"]["temperature"]["value"] == 18.5
    assert d["unassigned"] == [] and state["pending_question"] is None
    assert state["ready"] is True


async def test_ignore_unclear_number(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    first = ext([], "p3", "P3")
    first["unlabeled_numbers"] = [{"value": 19, "source": "19"}]
    second = ext([])
    second["unlabeled_numbers"] = [{"value": 19, "source": "19"}]  # LLM carried it over...
    second["drop_unlabeled"] = True                               # ...but flagged "ignore it"
    fake_llm.extract = [first, second]
    await s.send("p3 19")
    state = await s.send("ignore it")
    assert state["drafts"] == []          # nothing left to save or ask for P3
    assert state["dropped_numbers"] is True
    assert state["pending_question"] is None


async def test_bare_number_without_pond_still_asks_first(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    e = ext([])
    e["unlabeled_numbers"] = [{"value": 19.5, "source": "19.5"}]
    fake_llm.extract = [e]
    state = await Session().send("19.5")
    assert state["pending_question"]["type"] == "clarify_value"
    assert state["drafts"][0]["pond"]["status"] == "guessed"  # last pond suggested; confirmed after


async def test_unknown_pond_rejected(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], mentioned="P15", do_value=5)]
    state = await Session().send("P15 do 5")
    assert state["drafts"][0]["pond"]["status"] == "invalid"
    assert "No pond named 'P15'" in state["drafts"][0]["pond"]["message"]
    assert state["pending_question"]["type"] == "choose_pond"
    assert state["ready"] is False


async def test_llm_matched_pond_must_exist_in_db(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], "pond 99", "P99", do_value=5)]  # LLM hallucinated a pond
    state = await Session().send("pond 99 do 5")
    assert state["drafts"][0]["pond"]["status"] == "invalid"


async def test_range_check_overrides_llm_ok(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["Temperature"], "p1", "P1", temperature=45)]
    state = await Session().send("temp 45 p1")
    assert state["drafts"][0]["fields"]["temperature"]["status"] == "invalid"
    assert state["ready"] is False


async def test_both_forms_and_warning(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO", "Temperature"], "P2", "P2", do_value=2, temperature=29)]
    state = await Session("gemini").send("P2 DO 2 temp 29")
    assert state["ready"] is True
    assert state["drafts"][0]["fields"]["do_value"]["warning"].startswith("Low oxygen")
    assert state["drafts"][0]["llm"]["provider"] == "gemini"
    assert all(p == "gemini" for p, _ in fake_llm.calls)
