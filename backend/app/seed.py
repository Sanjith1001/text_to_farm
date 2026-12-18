"""Seed the SQLite database: demo user, 4 dummy ponds, and form definitions.

Run from the backend folder:  python -m app.seed
"""
import asyncio

from sqlalchemy import inspect, select

from app.deps import DEMO_USER_ID, async_session_maker, engine
from app.models import Base, FormField, Pond, User

PONDS = [
    ("P1", "North Block - Row A"),
    ("P2", "North Block - Row B"),
    ("P3", "East Block - Row A"),
    ("P4", "East Block - Row B"),
]

DEMO_USER_NAME = "Test User"
DEMO_LAST_POND = "P3"


def _pond_fields(form: str, form_label: str) -> list[FormField]:
    return [
        FormField(form=form, form_label=form_label, field_key="pond_name", label="Pond",
                  kind="pond", required=True, auto_filled=False, sort_order=1),
        FormField(form=form, form_label=form_label, field_key="pond_location", label="Pond Location",
                  kind="location", required=True, auto_filled=True, sort_order=2),
    ]


TIME_SLOTS = "Early morning|Morning|Afternoon|Evening|Night"
DEPTHS = "Surface|Bottom"


def _extra_fields(form: str, form_label: str, prefix: str) -> list[FormField]:
    """Two choice fields on every reading form: when and where in the pond it was measured."""
    return [
        # auto_filled: when the user doesn't say it, the current time picks the slot.
        FormField(form=form, form_label=form_label, field_key=f"{prefix}_time_slot", label="Time slot",
                  kind="choice", options=TIME_SLOTS, required=True, auto_filled=True, sort_order=3),
        FormField(form=form, form_label=form_label, field_key=f"{prefix}_depth", label="Depth",
                  kind="choice", options=DEPTHS, required=False, auto_filled=False, sort_order=4),
    ]


def form_definitions() -> list[FormField]:
    # Placeholder SOP values - replace with the farm's real ranges.
    return [
        *_pond_fields("DO", "Dissolved Oxygen"),
        FormField(
            form="DO", form_label="Dissolved Oxygen", field_key="do_value", label="DO",
            kind="number", unit="mg/L", required=True, sort_order=0,
            min_value=0, max_value=20, warn_low=3, warn_high=12,
            warn_low_message="Low oxygen - check aerators.",
            warn_high_message="Unusually high DO - re-check the meter.",
        ),
        *_extra_fields("DO", "Dissolved Oxygen", "do"),
        *_pond_fields("Temperature", "Water Temperature"),
        FormField(
            form="Temperature", form_label="Water Temperature", field_key="temperature", label="Temperature",
            kind="number", unit="°C", required=True, sort_order=0,
            min_value=18, max_value=36, warn_low=26, warn_high=32,
            warn_low_message="Below the 26-32 °C optimum for shrimp - growth slows.",
            warn_high_message="Above the 26-32 °C optimum - shrimp may be stressed.",
        ),
        *_extra_fields("Temperature", "Water Temperature", "temp"),
    ]


# Columns added after the first release: (table, column, SQL type). Added to an existing DB on start.
NEW_COLUMNS = [
    ("form_field", "options", "VARCHAR(200)"),
    ("do_reading", "time_slot", "VARCHAR(20)"),
    ("do_reading", "depth", "VARCHAR(20)"),
    ("temperature_reading", "time_slot", "VARCHAR(20)"),
    ("temperature_reading", "depth", "VARCHAR(20)"),
]


def _add_missing_columns(conn) -> None:
    insp = inspect(conn)
    for table, column, sql_type in NEW_COLUMNS:
        if column not in {c["name"] for c in insp.get_columns(table)}:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")


async def seed(reset: bool = True) -> None:
    async with engine.begin() as conn:
        if reset:
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)

    async with async_session_maker() as db:
        existing = (await db.execute(select(Pond))).scalars().first()
        if existing and not reset:
            # Existing DB: keep all data, only add form fields that are new in form_definitions().
            have = {(f, k) for f, k in (await db.execute(select(FormField.form, FormField.field_key))).all()}
            new = [f for f in form_definitions() if (f.form, f.field_key) not in have]
            if new:
                db.add_all(new)
                await db.commit()
            return

        ponds = [Pond(name=n, location=loc) for n, loc in PONDS]
        db.add_all(ponds)
        await db.flush()

        last = next(p for p in ponds if p.name == DEMO_LAST_POND)
        db.add(User(id=DEMO_USER_ID, name=DEMO_USER_NAME, last_pond_id=last.id))
        db.add_all(form_definitions())
        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed())
    print(f"Seeded {len(PONDS)} ponds, user '{DEMO_USER_NAME}' (last pond {DEMO_LAST_POND}), DO + Temperature forms.")
