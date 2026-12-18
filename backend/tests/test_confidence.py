from app.agent.confidence import score_draft, to_confirm
from app.agent.validation import validate_draft
from tests.test_validate import FORMS


def _score(forms, pond=None, unassigned=None, **fields):
    d = {
        "forms": forms,
        "pond": {"value": "P3", "location": "East", "status": "ok", "match": "exact", **(pond or {})},
        "fields": {k: {"status": "ok", "label": "exact", **v} for k, v in fields.items()},
        "unassigned": unassigned or [],
    }
    d, _, _ = validate_draft(d, FORMS)
    return score_draft(d, FORMS)


def test_clear_message_is_high():
    d = _score(["DO", "Temperature"], do_value={"value": 5}, temperature={"value": 29})
    assert d["confidence"]["tier"] == "high"
    assert to_confirm(d) == []


def test_pond_typo_is_medium():
    d = _score(["DO"], pond={"match": "corrected", "message": "Read 'pnd 3' as P3"}, do_value={"value": 5})
    assert d["confidence"]["tier"] == "medium"
    assert to_confirm(d) == ["Read 'pnd 3' as P3"]


def test_label_typo_is_medium():
    d = _score(["DO"], do_value={"value": 6, "label": "corrected", "source": "oxgen 6"})
    assert d["confidence"]["tier"] == "medium"
    assert d["fields"]["do_value"]["conf"]["kind"] == "label"


def test_warning_value_is_medium_until_confirmed():
    d = _score(["DO"], do_value={"value": 2})
    assert d["confidence"]["tier"] == "medium"
    assert d["fields"]["do_value"]["conf"]["kind"] == "warning"
    d = _score(["DO"], do_value={"value": 2, "confirmed": True})
    assert d["confidence"]["tier"] == "high"


def test_guessed_pond_and_invalid_value_are_low():
    assert _score(["DO"], pond={"status": "guessed"}, do_value={"value": 5})["confidence"]["tier"] == "low"
    assert _score(["Temperature"], temperature={"value": 45})["confidence"]["tier"] == "low"


def test_bare_number_fitting_one_range_is_medium_with_likely_form():
    d = _score([], unassigned=[{"value": 8.5, "source": "8.5"}])
    n = d["confidence"]["numbers"][0]
    assert d["confidence"]["tier"] == "medium" and n["likely"] == "DO" and n["fits"] == ["DO"]


def test_bare_number_fitting_both_ranges_is_low():
    d = _score([], unassigned=[{"value": 19, "source": "19"}])  # DO 0-20 and temp 18-36
    assert d["confidence"]["tier"] == "low" and d["confidence"]["numbers"][0]["likely"] is None


def test_answered_or_edited_values_count_as_sure():
    d = _score(["DO"], do_value={"value": 9, "label": "answered"})
    assert d["confidence"]["tier"] == "high"
