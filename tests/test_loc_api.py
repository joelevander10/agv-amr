"""The LOC page and its API (Flask test client, no server)."""
import asyncio

import pytest

import app.app as web
from drivers.loc_udp import LocEngine
from state import AMRState


@pytest.fixture
def client(tmp_path, monkeypatch):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    st = AMRState()
    st.current_mode = "armed"
    st.loc_engine = LocEngine(tags_file=str(tmp_path / "t.json"), mode="shadow")
    monkeypatch.setattr(web, "_state", st)
    web.app.testing = True
    yield web.app.test_client(), st
    loop.close()


def test_page_and_state(client):
    c, st = client
    assert c.get("/loc").status_code == 200
    d = c.get("/api/loc").get_json()
    assert d["tags"]["mode"] == "shadow" and d["loc"]["state"] == "NO_LINK"


def test_mode_and_commands(client, monkeypatch):
    import config
    monkeypatch.setattr(config, "LOC_ENABLED", True)
    c, st = client
    assert c.post("/api/loc/mode", json={"mode": "backup"}).get_json()["ok"]
    assert st.loc_engine.arbiter.mode == "backup"
    assert c.post("/api/loc/mode", json={"mode": "x"}).status_code == 400
    st.current_mode = "running"
    assert c.post("/api/loc/mode", json={"mode": "live"}).status_code == 409
    assert c.post("/api/loc/command", json={"name": "at_home"}).status_code == 409
    st.current_mode = "armed"
    assert c.post("/api/loc/command", json={"name": "at_home"}).get_json()["ok"]
    assert st.loc_commands == ["at_home"]
    st.loc_engine.table.teach("00CC", 1, 2, 0, 0)
    assert c.post("/api/loc/clear", json={"tag": "00CC"}).get_json()["cleared"] == 1
