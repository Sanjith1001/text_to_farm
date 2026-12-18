import asyncio
import copy
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import LAST_NODE, graph
from app.agent.llm import PROVIDER_LABELS, LLMError, normalize_provider
from app.agent.validation import GUESSED, OK, validate_draft
from app.deps import CurrentUser, async_session_maker, current_user, get_db_session
from app.schemas.agent import AgentInvokeRequest, SaveRequest, SessionRequest
from app.services import form_service, pond_service, reading_service

router = APIRouter(tags=["agent"])
log = logging.getLogger("text_to_farm.agent")

NEXT_STATUS = {
    "entry": "Understanding your message...",
    "classify": "Reading the values...",
    "extract_readings": "Checking the pond...",
    "resolve_pond": "Checking ranges...",
    "validate": "Writing reply...",
}


def sse(data: dict) -> str:
    return f"data: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


def tool_call_summary(node: str, update: dict) -> dict | None:
    if node == "classify":
        return {"tool": "classify", "args": {"intent": update.get("intent")}}
    if node == "extract_readings":
        return {"tool": "extract_readings", "args": update.get("extraction")}
    if node == "resolve_pond":
        drafts = update.get("drafts") or []
        return {"tool": "resolve_pond", "args": {
            "ponds": [(d.get("pond") or {}).get("value") for d in drafts],
            "pending_question": update.get("pending_question"),
            "nothing_extracted": update.get("nothing_extracted", False),
        }}
    if node == "validate":
        return {"tool": "validate", "args": {"ready": update.get("ready"), "issues": update.get("issues")}}
    return None


@router.post("/agent/invoke")
async def invoke_agent(
    payload: AgentInvokeRequest,
    user: CurrentUser = Depends(current_user),
):
    provider = normalize_provider(payload.llm_provider)

    async def event_generator():
        async with async_session_maker() as db:
            async for event in _run_turn(db):
                yield event

    async def _run_turn(db: AsyncSession):
        yield sse({"event": "status", "text": "Understanding your message..."})
        config = {"configurable": {"thread_id": payload.session_id, "db": db}}
        initial_state = {
            "messages": [{"role": "user", "content": payload.raw_input}],
            "raw_input": payload.raw_input,
            "llm_provider": provider,
            "user_id": user.id,
            "drafts": payload.all_drafts(),
        }
        tool_calls: list[dict] = []
        try:
            async for chunk in graph.astream(initial_state, config, stream_mode="updates"):
                for node, update in chunk.items():
                    summary = tool_call_summary(node, update or {})
                    if summary:
                        tool_calls.append(summary)
                        yield sse({"event": "tool_end", **summary})
                    if node in NEXT_STATUS:
                        yield sse({"event": "status", "text": NEXT_STATUS[node]})

            final = (await graph.aget_state(config)).values
            yield sse({
                "event": "draft",
                "drafts": final.get("drafts") or [],
                "ready": final.get("ready", False),
                "issues": final.get("issues", []),
                "pending_question": final.get("pending_question"),
            })

            text = final.get("final_response") or ""
            for i, word in enumerate(text.split(" ")):
                yield sse({"event": "token", "token": (" " if i else "") + word})
                await asyncio.sleep(0.015)

            log.info("session=%s provider=%s intent=%s ready=%s", payload.session_id, provider,
                     final.get("intent"), final.get("ready"))
            yield sse({
                "event": "final",
                "text": text,
                "intent": final.get("intent"),
                "tool_calls": tool_calls,
                "pending_question": final.get("pending_question"),
                "ready": final.get("ready", False),
                "llm_provider": provider,
                "model_used": final.get("router_model"),
                "responder_model": final.get("responder_model"),
            })
        except LLMError as e:
            label = PROVIDER_LABELS.get(e.provider, e.provider)
            other = " or ".join(v for k, v in PROVIDER_LABELS.items() if k != e.provider)
            msg = (f"⚠️ Sorry, {label} is unavailable right now ({e}). Please try again in a moment, "
                   f"or switch to {other} from the dropdown.")
            log.warning("LLM error: %s", e)
            yield sse({"event": "error", "provider": e.provider, "text": msg})
            yield sse({"event": "final", "text": msg, "tool_calls": tool_calls, "error": True,
                       "llm_provider": provider})
        except Exception as e:  # unexpected - keep the UI alive
            log.exception("Agent execution error")
            msg = f"⚠️ Sorry, something went wrong ({e}). Please try again."
            yield sse({"event": "error", "text": msg})
            yield sse({"event": "final", "text": msg, "tool_calls": tool_calls, "error": True,
                       "llm_provider": provider})

    return StreamingResponse(event_generator(), media_type="text/event-stream")


async def _clear_session(session_id: str, db: AsyncSession, note: str | None = None) -> None:
    config = {"configurable": {"thread_id": session_id, "db": db}}
    state = await graph.aget_state(config)
    if not state or not state.values:
        return
    update: dict = {"drafts": [], "pending_question": None, "ready": False}
    if note:
        update["messages"] = [{"role": "assistant", "content": note}]
    await graph.aupdate_state(config, update, as_node=LAST_NODE)


@router.post("/agent/save")
async def save_readings(
    payload: SaveRequest,
    db: AsyncSession = Depends(get_db_session),
    user: CurrentUser = Depends(current_user),
):
    """Save button: range check again on the server, then write the forms in ONE transaction.
    "Save all" writes every pond (all or nothing); "Save P1" (index set) writes only that pond
    and leaves the other ponds on the card."""
    form_defs = await form_service.get_form_definitions(db)
    all_drafts = [copy.deepcopy(d) for d in payload.all_drafts() if d]
    if not all_drafts:
        raise HTTPException(400, {"message": "There is nothing to save yet.", "issues": []})
    one = payload.index
    if one is not None and not 0 <= one < len(all_drafts):
        raise HTTPException(400, {"message": "That pond is no longer on the card.", "issues": []})
    drafts = [all_drafts[one]] if one is not None else all_drafts
    many = len(all_drafts) > 1

    # The same pond twice on the card is blocked, for one-pond saves too: merge or remove first.
    names = [str((d.get("pond") or {}).get("value") or "").strip().upper() for d in all_drafts]
    for draft in drafts:
        name = str((draft.get("pond") or {}).get("value") or "").strip()
        if name and names.count(name.upper()) > 1:
            raise HTTPException(400, {"message": f"{name} appears twice - please merge or remove one.",
                                      "issues": [f"{name}: listed twice"]})

    checked: list[tuple[dict, object]] = []
    for draft in drafts:
        pond_in = draft.get("pond") or {}
        pond = await pond_service.get_pond_by_name(db, pond_in.get("value"))
        if not pond:
            raise HTTPException(400, {"message": f"Sorry, there is no pond named '{pond_in.get('value')}'. Please choose a pond from the list.",
                                      "issues": ["Pond: unknown"]})
        if pond_in.get("status") == GUESSED:
            raise HTTPException(400, {"message": f"Could you please confirm the pond ({pond.name}) first?",
                                      "issues": ["Pond: not confirmed"]})
        draft["pond"] = {**pond_in, "value": pond.name, "location": pond.location, "status": OK}
        draft, issues, ready = validate_draft(draft, form_defs)
        if not ready:
            prefix = f"{pond.name} - " if many else ""
            raise HTTPException(400, {"message": "Sorry, a few values need a quick fix before saving.",
                                      "issues": [prefix + i for i in issues]})
        checked.append((draft, pond))

    def _part(r: dict) -> str:
        extra = ", ".join(x for x in (r.get("time_slot"), r.get("depth")) if x)
        return f"{r['form']} {r['value']:g} {r['unit']}" + (f" ({extra})" if extra else "")

    saved: list[dict] = []
    lines: list[str] = []
    try:
        for draft, pond in checked:
            llm_info = draft.get("llm") or {}
            records = await reading_service.save_draft(
                db, draft=draft, pond=pond, user_id=user.id,
                llm_provider=llm_info.get("provider"), model_used=llm_info.get("model"), commit=False,
            )
            saved += records
            lines.append(f"{' and '.join(_part(r) for r in records)} for {pond.name} ({pond.location})")
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    if len(lines) == 1:
        message = f"✅ Thank you! Saved {lines[0]}."
    else:
        message = "✅ Thank you! Saved:\n" + "\n".join(f"- {line}" for line in lines)

    remaining = [d for i, d in enumerate(all_drafts) if i != one] if one is not None else []
    if remaining:
        left = ", ".join(str((d.get("pond") or {}).get("value") or "a pond without a name") for d in remaining)
        message += f"\nStill on the card: {left}."
        await _keep_unsaved(payload.session_id, db, remaining, one, form_defs, note=message)
    else:
        await _clear_session(payload.session_id, db, note=message)
    return {"status": "saved", "records": saved, "message": message, "remaining": len(remaining)}


async def _keep_unsaved(session_id: str, db: AsyncSession, remaining: list[dict], saved_index: int,
                        form_defs: dict, note: str) -> None:
    """After a one-pond save: the session keeps the other ponds (with the user's card edits),
    and a question about a later pond moves up one place."""
    config = {"configurable": {"thread_id": session_id, "db": db}}
    state = await graph.aget_state(config)
    if not state or not state.values:
        return
    pending = state.values.get("pending_question")
    if pending:
        entry = pending.get("entry", 0) or 0
        pending = None if entry == saved_index else ({**pending, "entry": entry - 1} if entry > saved_index else pending)
    ready = not pending and all(validate_draft(copy.deepcopy(d), form_defs)[2] for d in remaining)
    await graph.aupdate_state(
        config,
        {"drafts": remaining, "pending_question": pending, "ready": ready,
         "messages": [{"role": "assistant", "content": note}]},
        as_node=LAST_NODE,
    )


@router.post("/agent/cancel")
async def cancel_draft(payload: SessionRequest, db: AsyncSession = Depends(get_db_session)):
    await _clear_session(payload.session_id, db, note="Draft discarded.")
    return {"status": "cancelled"}
