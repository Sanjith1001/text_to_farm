"""Confidence score for a draft, computed in code (never self-reported by the LLM).

The LLM only says HOW it read each item (label "exact" / "corrected", pond match "exact" /
"corrected"); this module turns that, the pond status and the DB range checks into a score:

    high   (> 0.85)     -> review card says "looks good", one tap on Save
    medium (0.50-0.85)  -> review card lists what to double-check; unclear numbers asked in chat
    low    (< 0.50)     -> don't guess: ask for the one missing piece (pending question)

The overall score is the lowest item score - one shaky item is enough to ask.
A field or pond the user typed, picked or confirmed counts as 1.0.
"""
from app.agent.validation import AMBIGUOUS, GUESSED, INVALID, OK, check_number, number_fields

HIGH, MEDIUM = 0.85, 0.50

# Scores per situation (kept in one place so they are easy to tune).
S_EXACT = 0.95          # "DO 5", "p3" - read as written
S_CORRECTED = 0.70      # "oxgen 6", "pnd 3" - typo fixed by the LLM
S_WARNING = 0.70        # valid, but outside the normal range (e.g. DO 2) - worth a second look
S_NUMBER_ONE_FIT = 0.65 # bare number that fits only one empty reading's valid range
S_NUMBER_UNCLEAR = 0.35 # bare number that fits several readings (or none) - ask
S_AMBIGUOUS = 0.30
S_GUESSED_POND = 0.30
S_INVALID = 0.10


def tier(score: float) -> str:
    return "high" if score > HIGH else "medium" if score >= MEDIUM else "low"


def _sure(item: dict) -> bool:
    return bool(item.get("edited") or item.get("confirmed"))


def _pond(pond: dict) -> dict:
    status = pond.get("status")
    if not pond.get("value") or status not in (OK, GUESSED):
        return {"score": 0.0, "kind": "pond", "reason": pond.get("message") or "Pond missing"}
    if status == GUESSED:
        return {"score": S_GUESSED_POND, "kind": "pond", "reason": "Pond guessed from the last pond used"}
    if _sure(pond) or pond.get("match") != "corrected":
        return {"score": 1.0 if _sure(pond) else S_EXACT, "kind": "pond", "reason": None}
    return {"score": S_CORRECTED, "kind": "pond",
            "reason": pond.get("message") or f"Read your pond as {pond['value']}"}


def _field(f: dict, fdef: dict) -> dict:
    value = f.get("value")
    if value in (None, ""):
        score = S_AMBIGUOUS if f.get("status") == AMBIGUOUS else 0.0
        return {"score": score, "kind": "missing", "reason": f.get("message")}
    if f.get("status") == INVALID:
        return {"score": S_INVALID, "kind": "invalid", "reason": f.get("message")}
    if f.get("status") == AMBIGUOUS and not f.get("edited"):
        return {"score": S_AMBIGUOUS, "kind": "ambiguous", "reason": f.get("message")}
    if _sure(f) or f.get("label") == "answered":
        return {"score": 1.0, "kind": None, "reason": None}
    if f.get("label") == "range":
        # A number sent with no label, placed by its valid range - always worth a double-check.
        return {"score": S_NUMBER_ONE_FIT, "kind": "label",
                "reason": f"{f.get('value')} had no label - read as {fdef['label']} (it only fits that range)"}
    if f.get("label") == "corrected":
        src = f.get("source")
        return {"score": S_CORRECTED, "kind": "label",
                "reason": f"Read '{src}' as {fdef['label']}" if src else f"Read as {fdef['label']}"}
    if f.get("warning"):
        return {"score": S_WARNING, "kind": "warning", "reason": f["warning"]}
    return {"score": S_EXACT, "kind": None, "reason": None}


def _number(u: dict, draft: dict, form_defs: dict) -> dict:
    """A bare number: which readings could it be, judged only by each reading's valid range."""
    value = u.get("value")
    fits, empty = [], []
    for form, fd in form_defs.items():
        nf = number_fields(fd)
        if not nf:
            continue
        if check_number(value, nf[0])[0] != INVALID:
            fits.append(form)
        held = (draft.get("fields") or {}).get(nf[0]["key"]) or {}
        if form not in (draft.get("forms") or []) or held.get("value") in (None, ""):
            empty.append(form)
    likely = fits[0] if len(fits) == 1 and fits[0] in empty else None
    if likely:
        return {"value": value, "score": S_NUMBER_ONE_FIT, "kind": "number", "likely": likely, "fits": fits,
                "reason": f"{value} has no label - it fits only the {likely} range"}
    reason = (f"{value} has no label and fits no reading's range" if not fits
              else f"{value} has no label and could be {' or '.join(fits)}")
    return {"value": value, "score": S_NUMBER_UNCLEAR, "kind": "number", "likely": None, "fits": fits,
            "reason": reason}


def score_draft(draft: dict | None, form_defs: dict) -> dict | None:
    """Adds `conf` to the pond and each reading, and draft["confidence"] = overall score + tier."""
    if not draft:
        return draft
    forms = [f for f in draft.get("forms") or [] if f in form_defs]
    unassigned = draft.get("unassigned") or []
    scores: list[float] = []

    pond = draft.get("pond") or {}
    if forms or unassigned:
        pond["conf"] = _pond(pond)
        scores.append(pond["conf"]["score"])

    fields = draft.get("fields") or {}
    for form in forms:
        for fdef in number_fields(form_defs[form]):
            f = fields.get(fdef["key"])
            if f is None:
                continue
            f["conf"] = _field(f, fdef)
            scores.append(f["conf"]["score"])

    numbers = [_number(u, draft, form_defs) for u in unassigned]
    scores += [n["score"] for n in numbers]

    overall = min(scores) if scores else 1.0
    draft["confidence"] = {"score": round(overall, 2), "tier": tier(overall), "numbers": numbers}
    return draft


def to_confirm(draft: dict | None) -> list[str]:
    """Reasons for every medium item - what the user is asked to double-check."""
    if not draft:
        return []
    out = []
    items = [draft.get("pond") or {}] + list((draft.get("fields") or {}).values())
    for it in items:
        c = it.get("conf") or {}
        if c and tier(c["score"]) == "medium" and c.get("reason"):
            out.append(c["reason"])
    out += [n["reason"] for n in (draft.get("confidence") or {}).get("numbers", []) if tier(n["score"]) == "medium"]
    return out


def overall_tier(drafts: list | None) -> str | None:
    """Worst tier over all ponds - one shaky pond is enough to ask."""
    scores = [(d.get("confidence") or {}).get("score") for d in drafts or [] if d]
    scores = [x for x in scores if x is not None]
    return tier(min(scores)) if scores else None


def to_confirm_all(drafts: list | None) -> list[str]:
    drafts = [d for d in drafts or [] if d]
    many = len(drafts) > 1
    out = []
    for d in drafts:
        pond = (d.get("pond") or {}).get("value") or "No pond"
        out += [f"{pond}: {r}" if many else r for r in to_confirm(d)]
    return out
