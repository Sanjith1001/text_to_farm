"""Several ponds in one message: one draft per pond, questions one at a time, Save all together."""
from httpx import ASGITransport, AsyncClient

from app.main import app
from tests.test_flow import Session, ext


def many(*entries, removed=()):
    return {"entries": list(entries), "removed_ponds": list(removed), "corrections": [], "out_of_scope": []}


def unlabeled(entry, *nums):
    entry["unlabeled_numbers"] = [{"value": n, "source": str(n)} for n in nums]
    return entry


def ponds(state):
    return [d["pond"]["value"] for d in state["drafts"]]


async def post_save(drafts):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        return await c.post("/api/agent/save", json={"session_id": "s-multi", "drafts": drafts})


async def test_three_ponds_in_one_message(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [many(ext(["DO"], "p1", "P1", do_value=3), ext(["DO"], "p2", "P2", do_value=4),
                             ext(["DO"], "p3", "P3", do_value=5.6))]
    state = await Session().send("do p1 3, p2 4, p3 5.6")
    assert ponds(state) == ["P1", "P2", "P3"]
    assert [d["fields"]["do_value"]["value"] for d in state["drafts"]] == [3, 4, 5.6]
    assert [d["pond"]["location"] for d in state["drafts"]][0] == "North Block - Row A"
    assert state["ready"] is True and state["pending_question"] is None

    r = await post_save(state["drafts"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["records"]) == 3
    assert "P1" in body["message"] and "P2" in body["message"] and "P3" in body["message"]


async def test_unclear_numbers_asked_pond_by_pond(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [
        many(unlabeled(ext([], "p1", "P1"), 18), unlabeled(ext([], "p2", "P2"), 19, 20)),
        # "DO" answers P1 only; P2's numbers are untouched.
        many(ext(["DO"], None, None, do_value=18), unlabeled(ext([], "p2", "P2"), 19, 20)),
    ]
    state = await s.send("p1 18,p2 19 20")
    q = state["pending_question"]
    assert (q["type"], q["value"], q["pond"], q["entry"]) == ("clarify_value", 18, "P1", 0)
    assert state["ready"] is False

    state = await s.send("DO")
    assert ponds(state) == ["P1", "P2"]
    assert state["drafts"][0]["fields"]["do_value"]["value"] == 18 and state["drafts"][0]["unassigned"] == []
    q = state["pending_question"]
    assert (q["value"], q["pond"], q["entry"]) == (19, "P2", 1)   # moves on to the next pond


async def test_pond_left_out_by_llm_is_kept(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "farm_entry"}]
    fake_llm.extract = [
        many(ext(["DO"], "p1", "P1", do_value=5), ext(["DO"], "p2", "P2", do_value=6)),
        many(ext(["DO", "Temperature"], "p1", "P1", do_value=5, temperature=29)),   # forgot P2
    ]
    await s.send("p1 do 5, p2 do 6")
    state = await s.send("p1 temp 29")
    assert ponds(state) == ["P1", "P2"]
    assert state["drafts"][1]["fields"]["do_value"]["value"] == 6


async def test_remove_a_pond(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "farm_entry"}]
    fake_llm.extract = [
        many(ext(["DO"], "p1", "P1", do_value=5), ext(["DO"], "p2", "P2", do_value=6)),
        many(ext(["DO"], "p1", "P1", do_value=5), removed=["P2"]),
    ]
    await s.send("p1 do 5, p2 do 6")
    state = await s.send("remove p2")
    assert ponds(state) == ["P1"]


async def test_two_values_for_one_reading_asks_which(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    p3 = ext(["DO"], "p3", "P3", do_value=None)
    p3["values"]["do_value"] = {"value": None, "status": "ambiguous", "options": [4.8, 15],
                                "message": "Two DO values for P3: 4.8 and 15. Which one is right?"}
    fake_llm.extract = [many(ext(["DO"], "p1", "P1", do_value=3), p3)]
    state = await Session().send("p1 do 3, p3 do 4.8 do 15")
    assert state["ready"] is False
    assert any(i.startswith("P3 - ") and "Which one is right" in i for i in state["issues"])


async def test_save_all_or_nothing(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [many(ext(["DO"], "p1", "P1", do_value=5), ext(["DO"], "p2", "P2", do_value=6))]
    state = await Session().send("p1 do 5, p2 do 6")
    drafts = state["drafts"]
    drafts[1]["fields"]["do_value"]["value"] = 99           # broken on the review card
    r = await post_save(drafts)
    assert r.status_code == 400 and r.json()["detail"]["issues"][0].startswith("P2 - ")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/api/readings")).json() == []      # P1 was not saved either


async def test_reading_named_for_another_pond_is_not_added(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    p4 = ext(["DO", "Temperature"], "p4", "P4", do_value=4.5, temperature=None)  # LLM leaked "temp" into P4
    fake_llm.extract = [many(ext(["DO", "Temperature"], "p1", "P1", do_value=5, temperature=29), p4)]
    state = await Session().send("p1 do 5 temp 29, p4 oxygen 4.5")
    assert [d["forms"] for d in state["drafts"]] == [["DO", "Temperature"], ["DO"]]
    assert state["ready"] is True


async def test_two_values_question_is_tracked_and_answered(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    p3 = ext(["DO"], "p3", "P3", do_value=None)
    p3["values"]["do_value"] = {"value": None, "status": "ambiguous", "options": [4.8, 15],
                                "message": "Two DO values for P3: 4.8 and 15. Which one is right?"}
    fake_llm.extract = [
        many(ext(["DO"], "p1", "P1", do_value=3), p3),
        many(ext(["DO"], "p1", "P1", do_value=3), ext(["DO"], None, None, do_value=4.8)),   # "4.8"
    ]
    state = await s.send("p1 do 3, p3 do 4.8 do 15")
    q = state["pending_question"]
    assert (q["type"], q["pond"], q["entry"], q["options"]) == ("choose_value", "P3", 1, [4.8, 15])

    state = await s.send("4.8")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P1", "P3"]
    assert state["drafts"][1]["fields"]["do_value"]["value"] == 4.8
    assert state["pending_question"] is None and state["ready"] is True


async def test_answer_without_pond_names_keeps_ponds_in_place(db_seeded, fake_llm):
    """The LLM returns every entry with no pond name (the reply named none): positions decide."""
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [
        many(unlabeled(ext([], "p1", "P1"), 18), unlabeled(ext([], "p2", "P2"), 19, 20), unlabeled(ext([], "p3", "P3"), 18.5)),
        many(ext(["DO"], None, None, do_value=18), ext(["DO", "Temperature"], None, None, do_value=19, temperature=20),
             unlabeled(ext([], None, None), 18.5)),
    ]
    await s.send("p1 18,p2 19 20,p3 18.5")
    state = await s.send("18 is DO, 19 is DO and 20 is temp")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P1", "P2", "P3"]
    assert [d["pond"]["status"] for d in state["drafts"]] == ["ok", "ok", "ok"]
    assert state["drafts"][1]["fields"]["temperature"]["value"] == 20
    q = state["pending_question"]
    assert (q["value"], q["pond"], q["entry"]) == (18.5, "P3", 2)
    assert {"value": 18, "now": "DO", "pond": "P1"} in state["answered_numbers"]


async def test_pond_order_kept_and_answer_confirmed_in_code(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [
        many(unlabeled(ext([], "p1", "P1"), 18), unlabeled(ext([], "p2", "P2"), 19)),
        many(ext(["DO"], None, None, do_value=18)),          # the LLM returned only the answered pond
    ]
    await s.send("p1 18, p2 19")
    state = await s.send("DO")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P1", "P2"]
    from app.agent.prompts.responder_prompt import RESPONDER_SYSTEM_PROMPT
    prompt = [u for sp, u in fake_llm.prompts if sp == RESPONDER_SYSTEM_PROMPT][-1]
    assert '"confirm_line": "Got it: **18** for **P1** is DO."' in prompt


async def test_labeling_two_numbers_same_reading_keeps_both_and_asks(db_seeded, fake_llm):
    """Bug seen live: "4.8 DO, 25 temp, 15 DO, 33 temp" lost 25/15/33 and put 4.8 as temperature."""
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    answer = ext(["DO", "Temperature"], None, None, do_value=None, temperature=None)
    answer["values"]["do_value"] = {"value": None, "status": "ambiguous", "options": [4.8, 15]}
    answer["values"]["temperature"] = {"value": None, "status": "ambiguous", "options": [25, 33]}
    fake_llm.extract = [many(unlabeled(ext([], "p3", "P3"), 4.8, 25, 15, 33)), many(answer)]
    await s.send("p3 4.8 25 15 33")
    state = await s.send("4.8 DO, 25 temp, 15 DO, 33 temp")
    f = state["drafts"][0]["fields"]
    assert f["do_value"]["value"] is None and f["do_value"]["options"] == [4.8, 15]
    assert f["temperature"]["value"] is None and f["temperature"]["options"] == [25, 33]
    assert all(a["now"] != "left out" for a in state["answered_numbers"])
    q = state["pending_question"]
    assert (q["type"], q["options"]) == ("choose_value", [4.8, 15])


async def test_out_of_range_value_is_a_tracked_question(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    fake_llm.extract = [
        many(ext(["DO"], "p1", "P1", do_value=5), ext(["Temperature"], "p3", "P3", temperature=4.8)),
        many(ext(["Temperature"], None, None, temperature=25)),   # bare "25", LLM returns one entry
    ]
    state = await s.send("p1 do 5, p3 temp 4.8")
    q = state["pending_question"]
    assert (q["type"], q["pond"], q["entry"], q["key"]) == ("fix_value", "P3", 1, "temperature")
    state = await s.send("25")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P1", "P3"]
    assert state["drafts"][0]["fields"]["do_value"]["value"] == 5            # P1 untouched
    assert state["drafts"][1]["fields"]["temperature"]["value"] == 25
    assert state["ready"] is True


async def test_reordered_nameless_entries_matched_by_id(db_seeded, fake_llm):
    """Seen live: the LLM returned the ponds out of order, without names, plus a duplicate."""
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "answer_to_pending"}]
    p2 = ext(["DO", "Temperature"], None, None, do_value=19, temperature=20); p2["id"] = 1
    p1 = ext(["DO"], None, None, do_value=18); p1["id"] = 0
    dup = unlabeled(ext([], None, None), 19, 20); dup["id"] = None          # stray copy
    p3 = unlabeled(ext([], None, None), 18.5); p3["id"] = 2
    fake_llm.extract = [
        many(ext(["DO"], "p1", "P1", do_value=18), unlabeled(ext([], "p2", "P2"), 19, 20), unlabeled(ext([], "p3", "P3"), 18.5)),
        many(p2, p1, dup, p3),
    ]
    await s.send("p1 do 18, p2 19 20, p3 18.5")
    state = await s.send("19 is DO and 20 is temp")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P1", "P2", "P3"]
    assert state["drafts"][0]["fields"]["do_value"]["value"] == 18
    assert state["drafts"][1]["fields"]["temperature"]["value"] == 20
    assert state["drafts"][2]["unassigned"] == [{"value": 18.5, "source": "18.5"}]
    assert state["pending_question"]["pond"] == "P3"


async def test_rename_single_pond(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": "farm_entry"}]
    fake_llm.extract = [ext(["DO"], "p3", "P3", do_value=5), ext(["DO"], "P4", "P4", do_value=5)]
    await s.send("p3 do 5")
    state = await s.send("not P3, it is P4")
    assert [d["pond"]["value"] for d in state["drafts"]] == ["P4"]


async def save_one(session_id, drafts, index):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        return await c.post("/api/agent/save", json={"session_id": session_id, "drafts": drafts, "index": index})


async def test_save_one_pond_keeps_the_others(db_seeded, fake_llm):
    from app.agent.graph import graph
    from app.deps import async_session_maker

    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [many(ext(["DO"], "p1", "P1", do_value=5), ext(["DO"], "p2", "P2", do_value=6),
                             ext(["DO"], "p3", "P3", do_value=4.8))]
    state = await s.send("p1 do 5, p2 do 6, p3 do 4.8")
    drafts = state["drafts"]
    drafts[2]["fields"]["do_value"]["value"] = 99      # P3 broken on the card - P2 can still be saved alone

    r = await save_one(s.id, drafts, 1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [x["pond"] for x in body["records"]] == ["P2"] and body["remaining"] == 2
    assert "Still on the card: P1, P3." in body["message"]

    async with async_session_maker() as db:
        kept = (await graph.aget_state({"configurable": {"thread_id": s.id, "db": db}})).values
    assert ponds(kept) == ["P1", "P3"]
    assert kept["drafts"][1]["fields"]["do_value"]["value"] == 99     # the card edit is kept
    assert kept["ready"] is False

    r = await save_one(s.id, kept["drafts"], 1)                        # P3 still broken
    assert r.status_code == 400
    r = await save_one(s.id, kept["drafts"], 0)                        # P1 is fine
    assert r.status_code == 200 and r.json()["remaining"] == 1


async def test_duplicate_pond_blocks_one_pond_save(db_seeded, fake_llm):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [many(ext(["DO"], "p1", "P1", do_value=5), ext(["DO"], "p2", "P2", do_value=6))]
    state = await s.send("p1 do 5, p2 do 6")
    drafts = state["drafts"]
    drafts[0]["pond"]["value"] = "P2"                                   # renamed on the card
    r = await save_one(s.id, drafts, 0)
    assert r.status_code == 400 and "appears twice" in r.json()["detail"]["message"]
