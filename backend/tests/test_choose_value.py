"""Answering "two DO values for P4, 12 and 5.6 - which one?" must never loop.

Replays the real session: "P2 1.8 33 P1 11 ,P4 12 5.6" then "5.6 DO 12 temp". The LLM put 5.6 in
DO but left 12 as an unlabeled number (it is too cold for a temperature), so it was range-filled
into DO again and the same question came back.
"""
from tests.test_flow import Session, ext
from tests.test_multi_pond import many, unlabeled


def first_message():
    return many(unlabeled(ext([], "P2", "P2"), 1.8, 33), unlabeled(ext([], "P1", "P1"), 11),
                unlabeled(ext([], "P4", "P4"), 12, 5.6))


def with_id(entry, i):
    entry["id"] = i
    return entry


def keep_p2_p1():
    return [with_id(ext(["DO", "Temperature"], None, None, do_value=1.8, temperature=33), 0),
            with_id(ext(["DO"], None, None, do_value=11), 1)]


async def start(fake_llm, answer_entry, intent="answer_to_pending"):
    s = Session()
    fake_llm.classify = [{"intent": "farm_entry"}, {"intent": intent}]
    fake_llm.extract = [first_message(), many(*keep_p2_p1(), with_id(answer_entry, 2))]
    state = await s.send("P2 1.8 33 P1 11 ,P4 12 5.6")
    q = state["pending_question"]
    assert (q["type"], q["pond"], q["entry"]) == ("choose_value", "P4", 2)
    assert sorted(q["options"]) == [5.6, 12]
    # P2 and P1 were placed by range
    assert state["drafts"][0]["fields"]["do_value"]["value"] == 1.8
    assert state["drafts"][0]["fields"]["temperature"]["value"] == 33
    assert state["drafts"][1]["fields"]["do_value"]["value"] == 11
    return s


async def test_other_value_left_unlabeled_goes_to_named_reading(db_seeded, fake_llm):
    # Exactly what Groq returned: Temperature in forms, but 12 left in unlabeled_numbers.
    s = await start(fake_llm, unlabeled(ext(["DO", "Temperature"], None, None, do_value=5.6), 12))
    state = await s.send("5.6 DO 12 temp")
    p4 = state["drafts"][2]
    assert p4["fields"]["do_value"]["value"] == 5.6 and p4["fields"]["do_value"]["status"] == "ok"
    assert p4["fields"]["temperature"]["value"] == 12
    assert p4["fields"]["temperature"]["status"] == "invalid"      # 12 °C is out of range
    assert p4["unassigned"] == []
    q = state["pending_question"]
    assert q["type"] == "fix_value" and q["form"] == "Temperature" and q["pond"] == "P4"


async def test_llm_fills_other_reading_itself(db_seeded, fake_llm):
    s = await start(fake_llm, ext(["DO", "Temperature"], None, None, do_value=5.6, temperature=12))
    state = await s.send("5.6 DO 12 temp")
    p4 = state["drafts"][2]
    assert p4["fields"]["do_value"]["value"] == 5.6
    assert p4["fields"]["temperature"]["status"] == "invalid"
    assert state["pending_question"]["type"] == "fix_value"


async def test_other_value_dropped_when_no_reading_given(db_seeded, fake_llm):
    # "5.6" alone, but the LLM still lists 12 as unlabeled: the user picked 5.6, 12 is gone.
    s = await start(fake_llm, unlabeled(ext(["DO"], None, None, do_value=5.6), 12))
    state = await s.send("5.6")
    p4 = state["drafts"][2]
    assert p4["fields"]["do_value"]["value"] == 5.6
    assert p4["forms"] == ["DO"] and p4["unassigned"] == []
    assert state["pending_question"] is None and state["ready"] is True


async def test_pick_the_first_option(db_seeded, fake_llm):
    s = await start(fake_llm, ext(["DO"], None, None, do_value=12))
    state = await s.send("12")
    assert state["drafts"][2]["fields"]["do_value"]["value"] == 12
    assert state["pending_question"] is None and state["ready"] is True


async def test_both_wrong_new_number(db_seeded, fake_llm):
    s = await start(fake_llm, ext(["DO"], None, None, do_value=7))
    state = await s.send("both wrong, it is 7")
    assert state["drafts"][2]["fields"]["do_value"]["value"] == 7
    assert state["pending_question"] is None and state["ready"] is True


async def test_fix_value_after_out_of_range(db_seeded, fake_llm):
    s = await start(fake_llm, unlabeled(ext(["DO", "Temperature"], None, None, do_value=5.6), 12))
    await s.send("5.6 DO 12 temp")
    fake_llm.classify.append({"intent": "answer_to_pending"})
    fake_llm.extract.append(many(*keep_p2_p1(),
                                 with_id(ext(["DO", "Temperature"], None, None, do_value=5.6, temperature=28), 2)))
    state = await s.send("28")
    p4 = state["drafts"][2]
    assert p4["fields"]["temperature"]["value"] == 28 and p4["fields"]["temperature"]["status"] == "ok"
    assert state["pending_question"] is None and state["ready"] is True
