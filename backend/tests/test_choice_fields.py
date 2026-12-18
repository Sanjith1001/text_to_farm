"""Time slot + Depth: the two choice fields on every reading form."""
import sqlite3
from datetime import datetime

import httpx

from app.agent.validation import check_choice, slot_for_hour, validate_draft
from app.config import settings
from app.main import app
from app.seed import seed
from app.services import form_service
from app.deps import async_session_maker


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def defs():
    async with async_session_maker() as db:
        return await form_service.get_form_definitions(db)


def draft(**fields):
    return {
        "forms": ["DO"],
        "pond": {"value": "P3", "location": "East Block - Row A", "status": "ok"},
        "fields": {"do_value": {"value": 5.5, "status": "ok"}, **{k: {"value": v} for k, v in fields.items()}},
        "source_text": ["p3 do 5.5"],
    }


def test_slot_for_hour():
    assert [slot_for_hour(h) for h in (5, 8, 13, 18, 22, 2)] == [
        "Early morning", "Morning", "Afternoon", "Evening", "Night", "Night"]


async def test_seeded_forms_have_time_slot_and_depth(db_seeded):
    d = await defs()
    for form, prefix in (("DO", "do"), ("Temperature", "temp")):
        keys = {f["key"]: f for f in d[form]["fields"]}
        assert keys[f"{prefix}_time_slot"]["options"][0] == "Early morning"
        assert keys[f"{prefix}_depth"]["options"] == ["Surface", "Bottom"]
        assert keys[f"{prefix}_depth"]["required"] is False


async def test_time_slot_auto_filled_and_depth_optional(db_seeded):
    out, issues, ready = validate_draft(draft(), await defs(), now=datetime(2026, 1, 1, 6, 0))
    assert ready and not issues
    assert out["fields"]["do_time_slot"]["value"] == "Early morning"
    assert out["fields"]["do_depth"]["value"] is None


async def test_choice_values_normalised_and_checked(db_seeded):
    d = await defs()
    out, _, ready = validate_draft(draft(do_time_slot="evening", do_depth="BOTTOM"), d)
    assert ready and out["fields"]["do_time_slot"]["value"] == "Evening" and out["fields"]["do_depth"]["value"] == "Bottom"
    out, issues, ready = validate_draft(draft(do_depth="middle"), d)
    assert not ready and any("Depth" in i for i in issues)
    assert check_choice("early-morning", {"label": "Time slot", "options": ["Early morning"]})[0] == "Early morning"


async def test_save_and_history_edit_keep_choices(db_seeded):
    async with client() as c:
        r = await c.post("/api/agent/save", json={"session_id": "s1", "draft": draft(do_time_slot="Morning", do_depth="Bottom")})
        assert r.status_code == 200, r.text
        rec = r.json()["records"][0]
        assert rec["time_slot"] == "Morning" and rec["depth"] == "Bottom"
        assert "(Morning, Bottom)" in r.json()["message"]

        row = (await c.get("/api/readings")).json()[0]
        assert row["time_slot"] == "Morning" and row["depth"] == "Bottom"

        r = await c.patch(f"/api/readings/DO/{rec['id']}", json={"value": 6, "pond": "P3", "time_slot": "night", "depth": ""})
        assert r.status_code == 200, r.text
        assert r.json()["time_slot"] == "Night" and r.json()["depth"] is None
        r = await c.patch(f"/api/readings/DO/{rec['id']}", json={"value": 6, "pond": "P3", "time_slot": "lunch"})
        assert r.status_code == 400


async def test_old_database_is_upgraded_without_losing_data(db_seeded):
    path = settings.database_url.split(":///", 1)[1]
    con = sqlite3.connect(path)
    con.execute("DELETE FROM form_field WHERE kind = 'choice'")
    con.commit()
    con.close()
    await seed(reset=False)  # what the app does on start
    d = await defs()
    assert any(f["key"] == "do_time_slot" for f in d["DO"]["fields"])
    assert sum(f["kind"] == "choice" for f in d["DO"]["fields"]) == 2  # not added twice
