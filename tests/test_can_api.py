from conftest import engineer
import asyncio
import time

import pytest

import app.app as web
from core.can_monitor import CanMonitor
from state import AMRState


@pytest.fixture
def client(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "CAN_MON_FOLDER", str(tmp_path))
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    st = AMRState()
    st.can_monitor = CanMonitor()
    st.can_monitor.link_up(time.monotonic(), "slcan0")
    st.can_monitor.on_rx(time.monotonic(), 0x186, b"\x01\x00\x02\x00\x02")
    monkeypatch.setattr(web, "_state", st)
    web.app.testing = True
    yield engineer(web.app.test_client())
    loop.close()


def test_page_api_snapshot(client):
    assert client.get("/can").status_code == 200
    d = client.get("/api/can").get_json()
    assert d["enabled"] and d["connected"] and d["ids"][0]["id"] == "186" and d["frames"]
    name = client.post("/api/can/snapshot").get_json()["name"]
    assert client.get("/api/can").get_json()["snapshots"][0]["name"] == name
    r = client.get(f"/api/can/snapshot/{name}")
    assert r.status_code == 200 and b"MGS1600" in r.data
    assert client.get("/api/can/snapshot/..%2Fconfig.py").status_code in (400, 404)
