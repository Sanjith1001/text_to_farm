"""Bare numbers that fit only one reading's valid range are filled in and flagged for a double-check.
DO valid range 0-20 mg/L, Temperature 18-36 °C (so only 18-20 fits both)."""
from app.agent.confidence import to_confirm_all
from tests.test_flow import Session, ext
from tests.test_multi_pond import many, unlabeled


def field(state, i, key):
    return state["drafts"][i]["fields"].get(key) or {}


async def test_single_fit_is_filled_and_flagged(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [unlabeled(ext([], "p3", "P3"), 4.8)]
    state = await Session().send("p3 4.8")
    d = state["drafts"][0]
    assert d["forms"] == ["DO"] and d["unassigned"] == []
    assert field(state, 0, "do_value")["value"] == 4.8 and field(state, 0, "do_value")["label"] == "range"
    assert d["confidence"]["tier"] == "medium"                       # double-check, not "looks good"
    assert any("had no label - read as DO" in r for r in to_confirm_all(state["drafts"]))
    assert state["pending_question"] is None and state["ready"] is True


async def test_your_example_p1_p3_p7(db_seeded, fake_llm):
    """P1 5.6 28 35 P3 4.8 P7 28 5.3"""
    fake_llm.classify = [{"intent": "farm_entry"}]
    p7 = unlabeled(ext([], "P7", None), 28, 5.3)
    fake_llm.extract = [many(unlabeled(ext([], "p1", "P1"), 5.6, 28, 35), unlabeled(ext([], "p3", "P3"), 4.8), p7)]
    state = await Session().send("P1 5.6 28 35 P3 4.8 P7 28 5.3")

    assert field(state, 0, "do_value")["value"] == 5.6                 # P1: DO by range
    t = field(state, 0, "temperature")                                # P1: 28 and 35 both temperature-only
    assert t["value"] is None and t["options"] == [28, 35]
    assert field(state, 1, "do_value")["value"] == 4.8                 # P3: DO by range
    assert field(state, 2, "temperature")["value"] == 28               # P7: both filled by range...
    assert field(state, 2, "do_value")["value"] == 5.3
    assert state["drafts"][2]["pond"]["status"] == "invalid"           # ...but the pond is still asked
    assert all(not d["unassigned"] for d in state["drafts"])

    q = state["pending_question"]                                     # first: which P1 temperature
    assert (q["type"], q["pond"], q["options"]) == ("choose_value", "P1", [28, 35])


async def test_number_fitting_both_ranges_is_still_asked(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [unlabeled(ext([], "p2", "P2"), 19)]
    state = await Session().send("p2 19")
    assert state["drafts"][0]["unassigned"] == [{"value": 19, "source": "19"}]
    assert state["pending_question"]["type"] == "clarify_value"


async def test_number_fitting_no_range_is_still_asked(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [unlabeled(ext([], "p2", "P2"), 50)]
    state = await Session().send("p2 50")
    assert state["pending_question"]["type"] == "clarify_value"


async def test_bare_number_for_a_reading_already_given_asks_which(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "farm_entry"}]
    fake_llm.extract = [unlabeled(ext(["Temperature"], "p1", "P1", temperature=28), 35)]
    state = await Session().send("p1 temp 28 35")
    t = field(state, 0, "temperature")
    assert t["status"] == "ambiguous" and t["options"] == [28, 35]
    assert state["pending_question"]["type"] == "choose_value"
