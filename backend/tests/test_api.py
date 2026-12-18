import json

import httpx

from app.main import app


def ready_draft(**overrides):
    d = {
        "forms": ["DO", "Temperature"],
        "pond": {"value": "P4", "location": "whatever the client says", "status": "ok"},
        "fields": {"do_value": {"value": 5.5, "status": "ok"}, "temperature": {"value": 29, "status": "ok"}},
        "source_text": ["p4 do 5.5 temp 29"],
        "llm": {"provider": "gemini", "model": "fake-model"},
    }
    d.update(overrides)
    return d


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_save_writes_both_forms_and_updates_last_pond(db_seeded):
    async with client() as c:
        r = await c.post("/api/agent/save", json={"session_id": "s1", "draft": ready_draft()})
        assert r.status_code == 200, r.text
        body = r.json()
        assert [x["form"] for x in body["records"]] == ["DO", "Temperature"]
        assert body["records"][0]["pond_location"] == "East Block - Row B"  # from DB, not client

        readings = (await c.get("/api/readings")).json()
        assert len(readings) == 2 and {x["llm_provider"] for x in readings} == {"gemini"}
        me = (await c.get("/api/me")).json()
        assert me["last_pond"]["name"] == "P4"


async def test_save_rejects_out_of_range(db_seeded):
    d = ready_draft()
    d["fields"]["temperature"]["value"] = 45
    async with client() as c:
        r = await c.post("/api/agent/save", json={"session_id": "s1", "draft": d})
        assert r.status_code == 400
        assert (await c.get("/api/readings")).json() == []


async def test_save_rejects_unknown_or_unconfirmed_pond(db_seeded):
    async with client() as c:
        r = await c.post("/api/agent/save", json={"session_id": "s1", "draft": ready_draft(
            pond={"value": "P15", "status": "ok"})})
        assert r.status_code == 400
        r = await c.post("/api/agent/save", json={"session_id": "s1", "draft": ready_draft(
            pond={"value": "P3", "status": "guessed"})})
        assert r.status_code == 400


async def test_edit_reading_from_history(db_seeded):
    async with client() as c:
        saved = (await c.post("/api/agent/save", json={"session_id": "s1", "draft": ready_draft()})).json()
        do_id = saved["records"][0]["id"]

        r = await c.patch(f"/api/readings/DO/{do_id}", json={"value": 2.5, "pond": "p2"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["value"] == 2.5 and body["pond"] == "P2"
        assert body["pond_location"] == "North Block - Row B"  # from the DB
        assert body["warning"].startswith("Low oxygen")

        rows = (await c.get("/api/readings")).json()
        do_row = next(x for x in rows if x["form"] == "DO")
        temp_row = next(x for x in rows if x["form"] == "Temperature")
        assert do_row["value"] == 2.5 and do_row["pond"] == "P2" and do_row["edited"] is True
        assert temp_row["edited"] is False  # untouched


async def test_edit_reading_rejects_bad_input(db_seeded):
    async with client() as c:
        saved = (await c.post("/api/agent/save", json={"session_id": "s1", "draft": ready_draft()})).json()
        t_id = saved["records"][1]["id"]
        assert (await c.patch(f"/api/readings/Temperature/{t_id}", json={"value": 45, "pond": "P4"})).status_code == 400
        assert (await c.patch(f"/api/readings/Temperature/{t_id}", json={"value": 29, "pond": "P15"})).status_code == 400
        assert (await c.patch("/api/readings/Temperature/999", json={"value": 29, "pond": "P4"})).status_code == 404
        assert (await c.patch(f"/api/readings/Feed/{t_id}", json={"value": 29, "pond": "P4"})).status_code == 404
        row = next(x for x in (await c.get("/api/readings")).json() if x["form"] == "Temperature")
        assert row["value"] == 29 and row["edited"] is False  # nothing changed


async def test_invoke_streams_events(db_seeded, fake_llm):
    fake_llm.classify = [{"intent": "unrelated"}]
    async with client() as c:
        r = await c.post("/api/agent/invoke", json={"session_id": "s2", "raw_input": "hello", "llm_provider": "gemini"})
        events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    kinds = [e["event"] for e in events]
    assert kinds[0] == "status" and kinds[-1] == "final"
    assert "draft" in kinds and "token" in kinds
    assert events[-1]["llm_provider"] == "gemini"


async def test_forms_and_ponds_endpoints(db_seeded):
    async with client() as c:
        forms = (await c.get("/api/forms")).json()
        ponds = (await c.get("/api/ponds")).json()
    assert set(forms) == {"DO", "Temperature"}
    temp = next(f for f in forms["Temperature"]["fields"] if f["key"] == "temperature")
    assert (temp["min"], temp["max"], temp["warn_low"], temp["warn_high"]) == (18, 36, 26, 32)
    assert len(ponds) == 4
