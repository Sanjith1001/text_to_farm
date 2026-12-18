from app.agent.validation import check_number, validate_draft

DO_DEF = {"key": "do_value", "label": "DO", "kind": "number", "unit": "mg/L", "min": 0, "max": 20,
          "warn_low": 3, "warn_high": 12, "warn_low_message": "Low oxygen - check aerators.",
          "warn_high_message": "High"}
TEMP_DEF = {"key": "temperature", "label": "Temperature", "kind": "number", "unit": "°C", "min": 18, "max": 36,
            "warn_low": 26, "warn_high": 32, "warn_low_message": "Cold", "warn_high_message": "Hot"}
FORMS = {
    "DO": {"label": "Dissolved Oxygen", "fields": [DO_DEF]},
    "Temperature": {"label": "Water Temperature", "fields": [TEMP_DEF]},
}


def _draft(forms, pond_status="ok", **values):
    return {
        "forms": forms,
        "pond": {"value": "P3", "location": "East", "status": pond_status},
        "fields": {k: {"value": v, "status": "ok"} for k, v in values.items()},
    }


def test_check_number_ranges():
    assert check_number(5, DO_DEF) == ("ok", None, None)
    assert check_number(2, DO_DEF)[2] == "Low oxygen - check aerators."
    status, msg, _ = check_number(45, TEMP_DEF)
    assert status == "invalid" and "18–36" in msg
    assert check_number("abc", DO_DEF)[0] == "invalid"


def test_ready_when_all_ok():
    _, issues, ready = validate_draft(_draft(["DO", "Temperature"], do_value=5, temperature=29), FORMS)
    assert ready and issues == []


def test_out_of_range_blocks_save_and_suggestion_used():
    d = _draft(["Temperature"], temperature=45)
    d["fields"]["temperature"]["suggestion"] = 25
    d, issues, ready = validate_draft(d, FORMS)
    assert not ready
    assert d["fields"]["temperature"]["status"] == "invalid"
    assert "Did you mean 25?" in d["fields"]["temperature"]["message"]


def test_missing_value_and_guessed_pond_not_ready():
    d, issues, ready = validate_draft(_draft(["DO"], pond_status="guessed", do_value=None), FORMS)
    assert not ready
    assert d["fields"]["do_value"]["status"] == "missing"
    assert any("guessed" in i for i in issues)


def test_ambiguous_from_llm_kept_until_edited():
    d = _draft(["DO"], do_value=5)
    d["fields"]["do_value"].update(status="ambiguous", message="5 or 50?", options=[5, 50])
    _, _, ready = validate_draft(d, FORMS)
    assert not ready
    d["fields"]["do_value"]["edited"] = True
    d, _, ready = validate_draft(d, FORMS)
    assert ready and d["fields"]["do_value"]["status"] == "ok"
