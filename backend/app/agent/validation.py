"""Range / completeness checks on a draft.

This does NOT read the user's text - the LLM does that. It only checks the values the LLM
extracted (or the user edited) against the form definitions stored in the DB. It is the
safety net that stops impossible values from being saved.
"""
from datetime import datetime
from typing import Any

OK, GUESSED, AMBIGUOUS, INVALID, MISSING = "ok", "guessed", "ambiguous", "invalid", "missing"


def _fmt(v: float | None) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else str(v)


def check_number(value: Any, fdef: dict) -> tuple[str, str | None, str | None]:
    """Return (status, error_message, warning) for one numeric value."""
    unit = fdef.get("unit") or ""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return INVALID, f"'{value}' is not a number.", None

    lo, hi = fdef.get("min"), fdef.get("max")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        return INVALID, (
            f"{_fmt(v)} {unit} is outside the valid range ({_fmt(lo)}–{_fmt(hi)} {unit}). Please re-check."
        ), None

    if fdef.get("warn_low") is not None and v < fdef["warn_low"]:
        return OK, None, fdef.get("warn_low_message") or "Below the normal range."
    if fdef.get("warn_high") is not None and v > fdef["warn_high"]:
        return OK, None, fdef.get("warn_high_message") or "Above the normal range."
    return OK, None, None


def number_fields(form_def: dict) -> list[dict]:
    return [f for f in form_def["fields"] if f["kind"] == "number"]


def choice_fields(form_def: dict) -> list[dict]:
    return [f for f in form_def["fields"] if f["kind"] == "choice"]


def slot_for_hour(hour: int) -> str:
    """Time slot for an hour of the day (used to auto-fill "Time slot")."""
    if 4 <= hour < 7:
        return "Early morning"
    if 7 <= hour < 11:
        return "Morning"
    if 11 <= hour < 16:
        return "Afternoon"
    if 16 <= hour < 20:
        return "Evening"
    return "Night"


def check_choice(value: Any, fdef: dict) -> tuple[str | None, str | None]:
    """Return (canonical option, error). Matching ignores case and spaces."""
    options = fdef.get("options") or []
    norm = str(value).strip().lower().replace(" ", "").replace("-", "")
    for o in options:
        if o.lower().replace(" ", "") == norm:
            return o, None
    return None, f"'{value}' is not a valid {fdef['label']}. Choose one of: {', '.join(options)}."


def _validate_choices(form_def: dict, fields: dict, issues: list[str], now: datetime | None) -> None:
    for fdef in choice_fields(form_def):
        f = fields.setdefault(fdef["key"], {})
        f.pop("warning", None)
        value = f.get("value")
        if value is None or value == "":
            if fdef.get("auto_filled"):
                slot = slot_for_hour((now or datetime.now()).hour)
                if slot in (fdef.get("options") or []):
                    f.update(value=slot, status=OK, message="From the current time.", auto=True)
                    continue
            if fdef.get("required"):
                f.update(value=None, status=MISSING, message=f"Please choose {fdef['label']}.")
                issues.append(f"{fdef['label']}: missing")
            else:
                f.update(value=None, status=OK, message=None)
            continue
        canon, err = check_choice(value, fdef)
        if err:
            f.update(status=INVALID, message=err)
            issues.append(f"{fdef['label']}: {err}")
            continue
        f.update(value=canon, status=OK)
        if f.get("edited"):
            f["message"] = "Edited by you."


def validate_draft(
    draft: dict | None, form_defs: dict[str, dict], now: datetime | None = None,
) -> tuple[dict | None, list[str], bool]:
    """Annotate draft fields with final statuses. Returns (draft, issues, ready_to_save)."""
    if not draft:
        return draft, [], False

    issues: list[str] = []
    forms = [f for f in draft.get("forms", []) if f in form_defs]
    draft["forms"] = forms
    fields: dict = draft.setdefault("fields", {})
    pond: dict = draft.setdefault("pond", {"value": None, "location": None, "status": MISSING})

    if forms:
        if not pond.get("value"):
            pond.update(status=MISSING, message="Please provide the pond name.")
        if pond.get("status") == INVALID:
            issues.append(f"Pond: {pond.get('message') or 'unknown pond'}")
        elif pond.get("status") == MISSING:
            issues.append("Pond: missing")
        elif pond.get("status") == GUESSED:
            issues.append(f"Pond: guessed as {pond.get('value')}, waiting for confirmation")

    for u in draft.get("unassigned") or []:
        issues.append(f"Unclear number: {u.get('value')} - is it DO or temperature?")

    for form in forms:
        for fdef in number_fields(form_defs[form]):
            key = fdef["key"]
            f = fields.setdefault(key, {})
            f["unit"] = fdef.get("unit")
            f.pop("warning", None)
            value = f.get("value")
            llm_status = f.get("status")
            llm_msg = f.get("message")
            edited = bool(f.get("edited"))

            if value is None or value == "":
                if llm_status == AMBIGUOUS and f.get("options") and not edited:
                    issues.append(f"{fdef['label']}: {llm_msg or 'unclear value, please choose'}")
                    continue
                f.update(status=MISSING, message=f"Please provide {fdef['label']}.")
                issues.append(f"{fdef['label']}: missing")
                continue

            status, err, warning = check_number(value, fdef)
            if status == INVALID:
                suggestion = f.get("suggestion")
                hint = ""
                if suggestion is not None and not edited and check_number(suggestion, fdef)[0] == OK:
                    hint = f" Did you mean {_fmt(float(suggestion))}?"
                    f["options"] = [suggestion]
                f.update(status=INVALID, message=err + hint)
                issues.append(f"{fdef['label']}: {f['message']}")
                continue

            if llm_status in (AMBIGUOUS, INVALID) and not edited:
                # The LLM saw a problem the range check cannot (e.g. unclear which number is which).
                issues.append(f"{fdef['label']}: {llm_msg or llm_status}")
                continue

            f["status"] = OK
            if edited:
                f["message"] = "Edited by you."
            if warning:
                f["warning"] = warning

        _validate_choices(form_defs[form], fields, issues, now)

    # Drop fields that belong to forms no longer in the draft.
    active_keys = {fd["key"] for form in forms for fd in number_fields(form_defs[form]) + choice_fields(form_defs[form])}
    for key in list(fields.keys()):
        if key not in active_keys:
            del fields[key]

    ready = bool(forms) and pond.get("status") == OK and not issues
    return draft, issues, ready
