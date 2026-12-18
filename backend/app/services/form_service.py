from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FormField


def _field_to_dict(f: FormField) -> dict:
    return {
        "key": f.field_key,
        "label": f.label,
        "kind": f.kind,
        "unit": f.unit,
        "required": f.required,
        "auto_filled": f.auto_filled,
        "min": f.min_value,
        "max": f.max_value,
        "warn_low": f.warn_low,
        "warn_high": f.warn_high,
        "warn_low_message": f.warn_low_message,
        "warn_high_message": f.warn_high_message,
        "options": f.options.split("|") if f.options else None,
    }


async def get_form_definitions(db: AsyncSession) -> dict[str, dict]:
    """{"DO": {"label": ..., "fields": [...]}, "Temperature": {...}} ordered by sort_order."""
    result = await db.execute(select(FormField).order_by(FormField.form, FormField.sort_order))
    forms: dict[str, dict] = {}
    for f in result.scalars().all():
        entry = forms.setdefault(f.form, {"label": f.form_label, "fields": []})
        entry["fields"].append(_field_to_dict(f))
    return forms
