from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, DoReading, Pond, TemperatureReading
from app.services import audit_service, pond_service

# form name -> (model, value column / draft field key)
FORM_MODELS = {
    "DO": (DoReading, "do_value"),
    "Temperature": (TemperatureReading, "temperature"),
}
# form name -> {draft field key: column} for the choice fields
EXTRA_COLUMNS = {
    "DO": {"do_time_slot": "time_slot", "do_depth": "depth"},
    "Temperature": {"temp_time_slot": "time_slot", "temp_depth": "depth"},
}


async def save_draft(
    db: AsyncSession,
    *,
    draft: dict,
    pond: Pond,
    user_id: int,
    llm_provider: str | None,
    model_used: str | None,
    commit: bool = True,
) -> list[dict]:
    """Save every form in a validated draft. Returns saved records.
    commit=False lets the caller save several ponds in one transaction."""
    now = datetime.now()
    raw_text = " | ".join(draft.get("source_text") or [])
    saved: list[dict] = []

    for form in draft["forms"]:
        model, key = FORM_MODELS[form]
        value = float(draft["fields"][key]["value"])
        extras = {col: (draft["fields"].get(fk) or {}).get("value") for fk, col in EXTRA_COLUMNS[form].items()}
        row = model(
            pond_id=pond.id, pond_location=pond.location, recorded_at=now, user_id=user_id,
            raw_text=raw_text, llm_provider=llm_provider, model_used=model_used, **{key: value}, **extras,
        )
        db.add(row)
        await db.flush()
        record = {
            "id": row.id, "form": form, "pond": pond.name, "pond_location": pond.location,
            "value": value, "unit": draft["fields"][key].get("unit"), **extras,
            "recorded_at": now.isoformat(timespec="seconds"),
        }
        audit_service.add_audit(
            db, user_id=user_id, action="create", form=form, record_id=row.id,
            after=record, llm_provider=llm_provider, model_used=model_used,
        )
        saved.append(record)

    await pond_service.set_last_pond(db, user_id, pond.id)
    if commit:
        await db.commit()
    return saved


class ReadingNotFound(Exception):
    pass


async def update_reading(
    db: AsyncSession, *, form: str, reading_id: int, value: float, pond: Pond, user_id: int,
    time_slot: str | None = None, depth: str | None = None, set_extras: bool = False,
) -> dict:
    """Manual correction from Readings History. Value and pond are already validated by the caller."""
    model, key = FORM_MODELS[form]
    row = await db.get(model, reading_id)
    if row is None:
        raise ReadingNotFound()
    old_pond = await db.get(Pond, row.pond_id)
    unit = "mg/L" if form == "DO" else "°C"
    before = {"pond": old_pond.name if old_pond else None, "pond_location": row.pond_location,
              "value": getattr(row, key), "unit": unit, "time_slot": row.time_slot, "depth": row.depth}

    setattr(row, key, float(value))
    row.pond_id = pond.id
    row.pond_location = pond.location
    if set_extras:
        row.time_slot, row.depth = time_slot, depth
    after = {"pond": pond.name, "pond_location": pond.location, "value": float(value), "unit": unit,
             "time_slot": row.time_slot, "depth": row.depth}

    audit_service.add_audit(
        db, user_id=user_id, action="update", form=form, record_id=row.id,
        before=before, after=after, llm_provider=None, model_used=None,
    )
    await db.commit()
    return {"id": row.id, "form": form, **after, "recorded_at": row.recorded_at.isoformat(timespec="seconds")}


async def list_readings(db: AsyncSession, limit: int = 100, user_id: int | None = None) -> list[dict]:
    edited = {
        (f, rid) for f, rid in (await db.execute(
            select(AuditLog.form, AuditLog.record_id).where(AuditLog.action == "update")
        )).all()
    }
    rows: list[dict] = []
    for form, (model, key) in FORM_MODELS.items():
        query = select(model, Pond.name).join(Pond, Pond.id == model.pond_id)
        if user_id is not None:
            query = query.where(model.user_id == user_id)
        result = await db.execute(query.order_by(model.recorded_at.desc()).limit(limit))
        for r, pond_name in result.all():
            rows.append({
                "id": r.id, "form": form, "pond": pond_name, "pond_location": r.pond_location,
                "value": getattr(r, key), "unit": "mg/L" if form == "DO" else "°C",
                "time_slot": r.time_slot, "depth": r.depth,
                "recorded_at": r.recorded_at.isoformat(timespec="seconds"),
                "llm_provider": r.llm_provider, "model_used": r.model_used, "raw_text": r.raw_text,
                "edited": (form, r.id) in edited,
            })
    rows.sort(key=lambda x: (x["recorded_at"], x["id"]), reverse=True)
    return rows[:limit]
