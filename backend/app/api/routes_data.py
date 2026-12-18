from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import PROVIDER_LABELS, api_key_for, model_for
from app.agent.validation import OK, check_choice, check_number, choice_fields, number_fields
from app.config import settings
from app.deps import CurrentUser, current_user, get_db_session
from app.schemas.agent import ReadingUpdate
from app.services import form_service, pond_service, reading_service

router = APIRouter(tags=["data"])


@router.get("/ponds")
async def get_ponds(db: AsyncSession = Depends(get_db_session)):
    return [{"id": p.id, "name": p.name, "location": p.location} for p in await pond_service.list_ponds(db)]


@router.get("/forms")
async def get_forms(db: AsyncSession = Depends(get_db_session)):
    return await form_service.get_form_definitions(db)


@router.get("/readings")
async def get_readings(db: AsyncSession = Depends(get_db_session)):
    return await reading_service.list_readings(db)


@router.patch("/readings/{form}/{reading_id}")
async def update_reading(
    form: str,
    reading_id: int,
    body: ReadingUpdate,
    db: AsyncSession = Depends(get_db_session),
    user: CurrentUser = Depends(current_user),
):
    """Correct a saved reading. Same checks as saving from the chat: pond must exist, value in range."""
    if form not in reading_service.FORM_MODELS:
        raise HTTPException(404, f"Unknown form '{form}'.")
    pond = await pond_service.get_pond_by_name(db, body.pond)
    if pond is None:
        raise HTTPException(400, f"No pond named '{body.pond}' is present.")

    defs = await form_service.get_form_definitions(db)
    fdef = number_fields(defs[form])[0]
    status, error, warning = check_number(body.value, fdef)
    if status != OK:
        raise HTTPException(400, error)

    # Choice fields: checked against the options in the DB, same as saving from the chat.
    set_extras = "time_slot" in body.model_fields_set or "depth" in body.model_fields_set
    extras: dict[str, str | None] = {}
    for cdef in choice_fields(defs[form]):
        column = reading_service.EXTRA_COLUMNS[form].get(cdef["key"])
        raw = getattr(body, column, None) if column else None
        if raw in (None, ""):
            if set_extras and cdef.get("required"):
                raise HTTPException(400, f"Please choose {cdef['label']}.")
            extras[column] = None
            continue
        canon, err = check_choice(raw, cdef)
        if err:
            raise HTTPException(400, err)
        extras[column] = canon

    try:
        record = await reading_service.update_reading(
            db, form=form, reading_id=reading_id, value=body.value, pond=pond, user_id=user.id,
            time_slot=extras.get("time_slot"), depth=extras.get("depth"), set_extras=set_extras,
        )
    except reading_service.ReadingNotFound:
        raise HTTPException(404, "Reading not found.")
    return {**record, "warning": warning}


@router.get("/me")
async def get_me(db: AsyncSession = Depends(get_db_session), user: CurrentUser = Depends(current_user)):
    u = await pond_service.get_user(db, user.id)
    last = await pond_service.get_last_pond(db, user.id)
    return {
        "id": user.id,
        "name": u.name if u else user.name,
        "last_pond": {"name": last.name, "location": last.location} if last else None,
    }


@router.get("/providers")
async def get_providers():
    return {
        "default": settings.default_llm_provider,
        "providers": [
            {"id": p, "label": label, "router_model": model_for(p, "router"),
             "responder_model": model_for(p, "responder"),
             "configured": bool(api_key_for(p))}
            for p, label in PROVIDER_LABELS.items()
        ],
    }
