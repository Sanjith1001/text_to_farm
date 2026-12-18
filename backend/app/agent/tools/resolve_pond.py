"""Step 3: turn the LLM extraction into the draft shown on the forms.

- verifies the pond the LLM matched really exists in the DB, and auto-fills its location
- no pond given -> suggests the user's last pond (status "guessed") and asks to confirm
- only a pond given -> asks which form
- unknown pond -> "No pond named X is present"

One message can cover several ponds: the LLM returns one entry per pond and each entry is
resolved on its own (resolve_entry). The result is a list of drafts, one per pond.
"""
from langchain_core.runnables import RunnableConfig

from app.agent.state import AgentState
from app.agent.validation import (AMBIGUOUS, GUESSED, INVALID, MISSING, OK, check_number, choice_fields,
                                  number_fields)
from app.services import pond_service


def _invalid_pond(name: str) -> dict:
    return {"value": name, "location": None, "status": INVALID, "message": f"No pond named '{name}' is present."}


def _same_number(a, b) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return False


def _is_form_word(text: str | None, ctx: dict, pending: dict) -> bool:
    """True if the 'pond' the LLM found is really a form name, e.g. the answer "Temperature"."""
    if not text:
        return False
    t = text.strip().lower()
    names = {n.lower() for key, form in ctx["forms"].items() for n in (key, form.get("label") or key)}
    if t in names:
        return True
    # While we wait for "DO or temperature?", a reply with no digit is never a pond like "P3".
    return pending.get("type") in ("clarify_value", "choose_form") and not any(c.isdigit() for c in t)


def _ok_pond(p, message: str | None = None, edited: bool = False) -> dict:
    return {"value": p.name, "location": p.location, "status": OK, "message": message, "edited": edited}


async def resolve_entry(db, ctx: dict, ext: dict, prev: dict, pending: dict, state: AgentState) -> dict:
    """One pond: the LLM entry for it + the draft it had before -> updated draft and what to ask."""

    pinfo = ext.get("pond") or {}
    values = ext.get("values") or {}
    ext_forms = [f for f in (ext.get("forms") or []) if f in ctx["forms"]]
    prev_forms = [f for f in prev.get("forms", []) if f in ctx["forms"]]
    forms = ext_forms or prev_forms
    if pending.get("type") == "clarify_value":
        # Answering "is 35 DO or temperature?" only ever adds a form - never drops one already filled.
        forms = prev_forms + [f for f in ext_forms if f not in prev_forms]

    matched = pinfo.get("matched_name")
    mentioned = pinfo.get("mentioned_text")
    if _is_form_word(mentioned or matched, ctx, pending) and not (
        matched and any(p["name"] == matched for p in ctx["ponds"])
    ):
        matched = mentioned = None  # "Temperature" is an answer, not a pond name
    confirmed = bool(pinfo.get("user_confirmed_suggestion"))
    has_values = any(isinstance(v, dict) and v.get("value") not in (None, "") for v in values.values())
    # Numbers the LLM could not tie to DO or temperature (e.g. "p3 9") - we ask, never guess.
    unlabeled = [
        {"value": u.get("value"), "source": u.get("source") or str(u.get("value"))}
        for u in (ext.get("unlabeled_numbers") or [])
        if isinstance(u, dict) and u.get("value") not in (None, "")
    ]
    dropped_unlabeled = bool(ext.get("drop_unlabeled")) and pending.get("type") == "clarify_value"
    if dropped_unlabeled:
        unlabeled = []  # "ignore it"

    # Answer to "what is 28 - DO or temperature?": the LLM picked the form but sometimes leaves
    # its value empty. Move the number we asked about into the field of the form it chose.
    if pending.get("type") == "clarify_value":
        asked = pending.get("value")
        for form in ext_forms:
            if form in (prev.get("forms") or []):
                continue
            for fdef in number_fields(ctx["forms"][form]):
                v = values.get(fdef["key"])
                # Fill only a truly empty field - not one waiting for "4.8 or 15?".
                if not isinstance(v, dict) or (v.get("value") in (None, "") and not v.get("options")):
                    values[fdef["key"]] = {"value": asked, "source": str(pending.get("source") or asked),
                                           "status": OK}
                    unlabeled = [u for u in unlabeled if u["value"] != asked]
                    has_values = True
        # The LLM may fill a field AND still list the number as unlabeled - then we would ask
        # about it again. A number that now sits in a field is answered (also covers one reply
        # for several numbers, e.g. "9 DO 35 temp").
        filled = [v.get("value") for v in values.values() if isinstance(v, dict)]
        filled += [o for v in values.values() if isinstance(v, dict) for o in (v.get("options") or [])]
        unlabeled = [u for u in unlabeled if not any(_same_number(u["value"], f) for f in filled)]

    # Answer to "45 °C is out of range - send the correct temperature": a bare "30" IS the new
    # value of that field. If the model left it unlabeled (and did not change the field), put it
    # there - otherwise 30 would be range-filled next to the bad 45 and asked "45 or 30?".
    if pending.get("type") == "fix_value" and unlabeled and pending.get("key"):
        key, old = pending["key"], pending.get("value")
        cur = values.get(key)
        cur = cur.get("value") if isinstance(cur, dict) else None
        if cur in (None, "") or _same_number(cur, old):
            new = next((u for u in unlabeled if not _same_number(u["value"], old)), None)
            if new:
                values[key] = {"value": new["value"], "source": new["source"], "status": OK, "label": "exact"}
                unlabeled = [u for u in unlabeled if u is not new]
                has_values = True

    # Answer to "two DO values, 12 and 5.6 - which one?": once one option is picked, the other
    # option must not come back as a loose number - it would be range-filled into the same
    # reading and the same question asked again (a loop). If the user gave it another reading
    # ("5.6 DO 12 temp") and the LLM added that form but left its value empty, it goes there
    # (validation then flags 12 °C as out of range); otherwise it is simply dropped.
    if pending.get("type") == "choose_value":
        options = pending.get("options") or []
        picked = values.get(pending.get("key"))
        picked = picked.get("value") if isinstance(picked, dict) else None
        if picked not in (None, "") and any(_same_number(picked, o) for o in options):
            rest = [u for u in unlabeled
                    if any(_same_number(u["value"], o) for o in options) and not _same_number(u["value"], picked)]
            unlabeled = [u for u in unlabeled if u not in rest]
            for u in rest:
                for form in ext_forms:
                    if form == pending.get("form"):
                        continue
                    fdef = (number_fields(ctx["forms"][form]) or [None])[0]
                    v = values.get(fdef["key"]) if fdef else None
                    if fdef and (not isinstance(v, dict) or v.get("value") in (None, "")):
                        values[fdef["key"]] = {"value": u["value"], "source": u["source"], "status": OK,
                                               "label": "exact"}
                        break

    if (not ext_forms and not matched and not mentioned and not confirmed and not has_values and not unlabeled
            and not dropped_unlabeled):
        # Farm-related message, but nothing usable was read - keep the current draft as it is.
        return {"draft": prev or None, "pending_question": pending or None, "answered": [],
                "dropped": False, "nothing": True}

    # ---- pond -------------------------------------------------------------------------
    prev_pond = prev.get("pond") or {}
    pond: dict
    if matched:
        p = await pond_service.get_pond_by_name(db, matched)
        if p:
            msg = pinfo.get("note")
            # How the LLM read the pond: "p3" -> exact, "pnd 3" -> corrected (feeds the confidence score).
            match = pinfo.get("match") if pinfo.get("match") in ("exact", "corrected") else (
                "corrected" if msg else "exact")
            confirmed = False
            if pending.get("type") == "confirm_pond" and p.name == pending.get("pond"):
                msg, confirmed = "Confirmed by you.", True
            elif (prev.get("pond") or {}).get("value") == p.name and (
                    prev["pond"].get("confirmed") or prev["pond"].get("edited")):
                confirmed = True  # already confirmed earlier - repeating it doesn't make it less sure
            pond = {**_ok_pond(p, msg), "match": match, "confirmed": confirmed}
        else:
            pond = _invalid_pond(mentioned or matched)
    elif mentioned:
        pond = _invalid_pond(mentioned)
    elif confirmed and pending.get("type") == "confirm_pond":
        p = await pond_service.get_pond_by_name(db, pending.get("pond"))
        pond = {**_ok_pond(p, "Confirmed by you."), "confirmed": True} if p else _invalid_pond(pending.get("pond") or "?")
    elif prev_pond.get("value") and prev_pond.get("status") in (OK, GUESSED, INVALID):
        pond = dict(prev_pond)
        if pond.get("status") != INVALID:
            p = await pond_service.get_pond_by_name(db, pond["value"])
            if p:
                pond["location"] = p.location
    elif (forms or unlabeled) and ctx.get("last_pond"):
        last = ctx["last_pond"]
        pond = {"value": last["name"], "location": last["location"], "status": GUESSED,
                "message": f"Guessed: last pond used ({last['name']}). Please confirm."}
    else:
        pond = {"value": None, "location": None, "status": MISSING, "message": "Please provide the pond name."}

    # ---- fields -----------------------------------------------------------------------
    prev_fields = prev.get("fields") or {}
    fields: dict = {}
    for form in forms:
        for fdef in number_fields(ctx["forms"][form]):
            key = fdef["key"]
            v = values.get(key) if isinstance(values.get(key), dict) else {}
            pf = prev_fields.get(key) or {}
            value = v.get("value")
            if value in (None, "") and pf.get("value") not in (None, ""):
                fields[key] = dict(pf)  # the LLM dropped a value we already had
                continue
            if (pending.get("type") == "clarify_value" and value == pending.get("value")
                    and pf.get("value") not in (None, "") and pf.get("value") != value):
                # "p3 do 5.6 9" -> "9 is DO": never overwrite 5.6 silently - ask which one is right.
                old = pf.get("value")
                fields[key] = {
                    "value": None, "unit": fdef.get("unit"), "status": AMBIGUOUS,
                    "message": f"Two {fdef['label']} values: {old} and {value}. Which one is right?",
                    "options": [old, value], "suggestion": None, "source": v.get("source"), "edited": False,
                }
                continue
            same = value == pf.get("value")
            # How the reading was named: "DO 5" exact, "oxgen 5" corrected, or the user's answer to
            # "is 9 DO or temperature?" (answered). Kept from earlier turns while the value is unchanged.
            label = v.get("label") if v.get("label") in ("exact", "corrected") else "exact"
            if same and pf.get("label"):
                label = pf["label"]
            if (pending.get("type") == "clarify_value" and _same_number(value, pending.get("value"))
                    and not same):
                label = "answered"
            fields[key] = {
                "value": value,
                "unit": fdef.get("unit"),
                "status": v.get("status") or OK,
                "message": v.get("message"),
                "options": v.get("options") or [],
                "suggestion": v.get("suggestion"),
                "source": v.get("source"),
                "label": label,
                "edited": bool(pf.get("edited")) and same,
                "confirmed": bool(pf.get("confirmed")) and same,
            }

        # Choice fields (time slot, depth): take the LLM's value, else keep what we had.
        # Left empty -> validation auto-fills the time slot from the clock; depth stays optional.
        for fdef in choice_fields(ctx["forms"][form]):
            key = fdef["key"]
            v = values.get(key) if isinstance(values.get(key), dict) else {}
            pf = prev_fields.get(key) or {}
            value = v.get("value")
            if value in (None, ""):
                if pf.get("value") not in (None, ""):
                    fields[key] = dict(pf)
                continue
            fields[key] = {"value": value, "status": OK, "message": v.get("message"), "source": v.get("source"),
                           "edited": bool(pf.get("edited")) and value == pf.get("value")}

    # ---- bare numbers that fit only ONE reading's valid range ----------------------------
    # e.g. "p3 4.8": 4.8 can only be DO (temperature starts at 18) -> fill DO and flag it for a
    # double-check on the review card (label "range", medium confidence) instead of asking.
    # Two such numbers for the same reading -> "which one is right?". A number that fits both
    # readings (18-20) or none stays unclear and is asked about.
    by_form: dict[str, list[dict]] = {}
    still_unclear: list[dict] = []
    for u in unlabeled:
        fits = [form for form, fd in ctx["forms"].items() for nf in number_fields(fd)[:1]
                if check_number(u["value"], nf)[0] != INVALID]
        if len(fits) == 1:
            by_form.setdefault(fits[0], []).append(u)
        else:
            still_unclear.append(u)
    for form, nums in by_form.items():
        fdef = number_fields(ctx["forms"][form])[0]
        key = fdef["key"]
        cur = (fields.get(key) or {}).get("value") if form in forms else None
        values_now = ([cur] if cur not in (None, "") else []) + [u["value"] for u in nums]
        if form not in forms:
            forms = forms + [form]
        if len(values_now) == 1:
            u = nums[0]
            fields[key] = {"value": u["value"], "unit": fdef.get("unit"), "status": OK, "message": None,
                           "options": [], "suggestion": None, "source": u["source"], "label": "range",
                           "edited": False, "confirmed": False}
        else:
            shown = " and ".join(str(v) for v in values_now)
            fields[key] = {"value": None, "unit": fdef.get("unit"), "status": AMBIGUOUS,
                           "message": f"Two {fdef['label']} values for {pond.get('value') or 'this pond'}: "
                                      f"{shown}. Which one is right?",
                           "options": values_now, "suggestion": None, "source": None, "edited": False}
    unlabeled = still_unclear

    # ---- what to ask next ---------------------------------------------------------------
    pending_question = None
    if pond["status"] == INVALID:
        pending_question = {"type": "choose_pond", "name": pond["value"]}
    elif unlabeled:
        pending_question = {"type": "clarify_value", "value": unlabeled[0]["value"],
                            "source": unlabeled[0]["source"], "pond": pond.get("value")}
    elif choice := next(((form, fdef) for form in forms for fdef in number_fields(ctx["forms"][form])
                         if (fields.get(fdef["key"]) or {}).get("status") == AMBIGUOUS
                         and (fields.get(fdef["key"]) or {}).get("value") in (None, "")
                         and (fields.get(fdef["key"]) or {}).get("options")), None):
        # "Two DO values: 4.8 and 15 - which one?" is a real question, so the reply ("4.8") is
        # read as the answer to it.
        form, fdef = choice
        pending_question = {"type": "choose_value", "form": form, "key": fdef["key"],
                            "options": fields[fdef["key"]]["options"], "pond": pond.get("value")}
    elif not forms and pond["status"] == OK and not dropped_unlabeled:
        pending_question = {"type": "choose_form", "pond": pond["value"]}
    elif pond["status"] == GUESSED:
        pending_question = {"type": "confirm_pond", "pond": pond["value"]}

    corrections = list(prev.get("corrections") or [])
    for c in ext.get("corrections") or []:
        if c not in corrections:
            corrections.append(c)

    # Unclear numbers this reply settled, e.g. [{"value": 8.5, "now": "DO"}] - so the reply
    # confirms the right number instead of mixing it up with the next one we ask about.
    answered = []
    if pending.get("type") == "clarify_value":
        for u in prev.get("unassigned") or []:
            if any(_same_number(u.get("value"), s["value"]) for s in unlabeled):
                continue
            now = next((f for f in forms for fdef in number_fields(ctx["forms"][f])
                        if _same_number((fields.get(fdef["key"]) or {}).get("value"), u.get("value"))), None)
            if now is None:  # one of two values for the same reading - asked next
                now = next((f"{f} (one of two values)" for f in forms for fdef in number_fields(ctx["forms"][f])
                            if any(_same_number(o, u.get("value"))
                                   for o in (fields.get(fdef["key"]) or {}).get("options") or [])), None)
            answered.append({"value": u.get("value"), "now": now or "left out"})

    draft = {
        "forms": forms,
        "pond": pond,
        "fields": fields,
        "unassigned": unlabeled,
        "corrections": corrections,
        "out_of_scope": ext.get("out_of_scope") or [],
        "unparsed": ext.get("unparsed") or "",
        "source_text": list(prev.get("source_text") or []) + [state.get("raw_input", "")],
        "llm": {"provider": state["llm_provider"], "model": state.get("router_model")},
    }
    return {"draft": draft, "pending_question": pending_question, "answered": answered,
            "dropped": dropped_unlabeled, "nothing": False}


def _pond_key(name) -> str:
    return str(name or "").strip().lower()


def _has_content(d: dict | None) -> bool:
    return bool(d and (d.get("forms") or d.get("unassigned") or (d.get("pond") or {}).get("value")))


async def run(state: AgentState, config: RunnableConfig) -> dict:
    db = config["configurable"]["db"]
    ctx = state["context"]
    ext_all = state.get("extraction") or {}
    prevs = [d for d in (state.get("drafts") or []) if d]
    pending = state.get("pending_question") or {}
    pend_idx = pending.get("entry", 0) if pending else None

    # One entry per pond. (An old-style single extraction counts as one entry.)
    entries = ext_all.get("entries")
    if not isinstance(entries, list):
        entries = [ext_all]
    entries = [e for e in entries if isinstance(e, dict)]
    if not entries:
        entries = [{}]
    removed = {_pond_key(n) for n in (ext_all.get("removed_ponds") or [])}

    # Which earlier draft does each entry continue? 1) the "id" the LLM echoed back, 2) the same
    # pond name, 3) a lone entry with no pond = the pond the question was about.
    match: dict[int, int] = {}
    used: set[int] = set()
    for i, e in enumerate(entries):
        j = e.get("id")
        if isinstance(j, int) and not isinstance(j, bool) and 0 <= j < len(prevs) and j not in used:
            match[i], used = j, used | {j}
    for i, e in enumerate(entries):
        name = _pond_key((e.get("pond") or {}).get("matched_name"))
        if i in match or not name:
            continue
        for j, d in enumerate(prevs):
            if j not in used and _pond_key((d.get("pond") or {}).get("value")) == name:
                match[i], used = j, used | {j}
                break
    skip: set[int] = set()
    for i, e in enumerate(entries):
        if i in match:
            continue
        pinfo = e.get("pond") or {}
        text = pinfo.get("matched_name") or pinfo.get("mentioned_text")
        # "Temperature" given as an answer is not a pond name.
        has_name = bool(text) and not _is_form_word(text, ctx, pending)
        if not prevs:
            continue  # the very first entry
        if len(entries) == 1 and len(prevs) == 1 and 0 not in used:
            match[i], used = 0, used | {0}   # one pond: a reply, or a rename ("not P3, it is P5")
        elif has_name:
            continue  # a new pond
        elif len(entries) == 1 and pend_idx is not None and pend_idx not in used:
            match[i], used = pend_idx, used | {pend_idx}
        elif len(entries) == len(prevs) and i not in used and i < len(prevs) and all(
                not isinstance(x.get("id"), int) for x in entries):
            match[i], used = i, used | {i}   # older output without ids: same position
        else:
            skip.add(i)  # can't tell which pond it is - never invent one (earlier ponds are kept)

    shared = {"corrections": ext_all.get("corrections") or [], "out_of_scope": ext_all.get("out_of_scope") or [],
              "unparsed": ext_all.get("unparsed") or ""}
    drafts: list[dict] = []
    pendings: list[dict | None] = []
    order: list[float] = []   # earlier ponds keep their place; new ponds go after them
    answered: list[dict] = []
    dropped = False
    all_nothing = True
    for i, e in enumerate(entries):
        if i in skip:
            continue
        j = match.get(i)
        prev = prevs[j] if j is not None else {}
        if _pond_key((prev.get("pond") or {}).get("value")) in removed and removed:
            continue
        entry = {**e, "corrections": (e.get("corrections") or []) + (shared["corrections"] if i == 0 else []),
                 "out_of_scope": e.get("out_of_scope") or (shared["out_of_scope"] if i == 0 else []),
                 "unparsed": e.get("unparsed") or (shared["unparsed"] if i == 0 else "")}
        own_pending = pending if (pending and j is not None and j == pend_idx) else {}
        if len(entries) > 1 and not own_pending:
            # Several ponds: a reading with no value for this pond (and not there before) was
            # named for another pond in the message - don't ask this pond for it.
            prev_forms = prev.get("forms") or []
            def _given(form: str) -> bool:
                vals = entry.get("values") or {}
                return any(isinstance(vals.get(fd["key"]), dict)
                           and (vals[fd["key"]].get("value") not in (None, "") or vals[fd["key"]].get("options"))
                           for fd in number_fields(ctx["forms"].get(form, {"fields": []})))
            entry["forms"] = [f for f in entry.get("forms") or [] if f in prev_forms or _given(f)]
        r = await resolve_entry(db, ctx, entry, prev, own_pending, state)
        all_nothing = all_nothing and r["nothing"]
        d = r["draft"]
        if _pond_key((d or {}).get("pond", {}).get("value")) in removed:
            continue
        pond_name = ((d or {}).get("pond") or {}).get("value")
        answered += [{**a, "pond": pond_name} for a in r["answered"]]
        dropped = dropped or r["dropped"]
        # A pond with nothing left to save or ask about is not a draft any more.
        if d and (d.get("forms") or d.get("unassigned") or r["pending_question"]):
            drafts.append(d)
            pendings.append(r["pending_question"])
            order.append(j if j is not None else len(prevs) + i)

    if all_nothing:
        # Farm-related message, but nothing usable was read - keep the drafts as they are.
        return {"drafts": prevs, "pending_question": pending or None, "nothing_extracted": True}

    # Earlier ponds the LLM left out (and the user did not remove) are kept, never lost silently.
    for j, d in enumerate(prevs):
        if j not in used and _has_content(d) and _pond_key((d.get("pond") or {}).get("value")) not in removed:
            drafts.append(d)
            pendings.append(None)
            order.append(j)
    ranked = sorted(range(len(drafts)), key=lambda k: order[k])
    drafts = [drafts[k] for k in ranked]
    pendings = [pendings[k] for k in ranked]

    # Ask one thing at a time: the first pond that still needs something.
    pending_question = None
    for idx, q in enumerate(pendings):
        if q:
            pending_question = {**q, "entry": idx, "pond": q.get("pond") or (drafts[idx].get("pond") or {}).get("value")}
            break
    return {"drafts": drafts, "pending_question": pending_question, "answered_numbers": answered,
            "dropped_numbers": dropped}
