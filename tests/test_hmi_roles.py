"""Web HMI roles: operator (HOME, MANUAL, ERRORS) and engineering mode (PIN)."""
import asyncio

import pytest

import app.app as web
import config
from state import AMRState


@pytest.fixture
def client():
    asyncio.set_event_loop(asyncio.new_event_loop())
    web._state = AMRState()
    web._pin_fails.clear()
    web.app.testing = True
    return web.app.test_client()


OPERATOR_PAGES = ["/", "/manual", "/errors"]
ENGINEER_PAGES = ["/io", "/can", "/rfid", "/trolley", "/params"]


def test_operator_sees_three_pages_only(client):
    for p in OPERATOR_PAGES:
        r = client.get(p)
        assert r.status_code == 200, p
        html = r.get_data(as_text=True)
        assert 'href="/io"' not in html and 'href="/params"' not in html
        assert "hmiPinPad()" in html                       # ENGINEER button
    for p in ENGINEER_PAGES:
        r = client.get(p)
        assert r.status_code == 302, p
        assert r.headers["Location"].endswith("/?engineer=1&next=" + p)


def test_operator_apis_open_engineer_apis_closed(client):
    assert client.get("/api/state").status_code == 200
    assert client.get("/api/errors").status_code == 200
    assert client.get("/api/runlogs").status_code == 200
    for method, url in [("get", "/api/io"), ("post", "/api/io/do"), ("get", "/api/params"),
                        ("post", "/api/params/features"), ("get", "/api/can"), ("get", "/api/rfid"),
                        ("post", "/api/rfid/tzbot/write"), ("post", "/api/autotune/start"),
                        ("post", "/api/calibration/start"), ("post", "/api/trolley/write")]:
        r = getattr(client, method)(url, json={})
        assert r.status_code == 403, url
        assert r.get_json()["error"] == "engineering mode required"


def test_wrong_pin_then_right_pin(client):
    r = client.post("/api/hmi/login", json={"pin": "1234"})
    assert r.status_code == 401 and r.get_json()["ok"] is False
    assert client.get("/io").status_code == 302
    r = client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN})
    assert r.status_code == 200 and r.get_json()["role"] == "engineer"
    assert client.get("/api/hmi/role").get_json()["role"] == "engineer"
    for p in ENGINEER_PAGES + OPERATOR_PAGES:
        assert client.get(p).status_code == 200, p
    html = client.get("/").get_data(as_text=True)
    assert 'href="/params"' in html and "hmiExitEngineer()" in html
    assert client.get("/api/io").status_code == 200


def test_exit_engineering(client):
    client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN})
    assert client.post("/api/hmi/logout").get_json()["role"] == "operator"
    assert client.get("/params").status_code == 302
    assert client.get("/api/params").status_code == 403


def test_lock_after_five_wrong_pins(client):
    for _ in range(4):
        assert client.post("/api/hmi/login", json={"pin": "0000"}).status_code == 401
    assert client.post("/api/hmi/login", json={"pin": "0000"}).status_code == 429
    # locked: even the right PIN is refused for a while
    assert client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN}).status_code == 429


def test_engineering_mode_times_out(client, monkeypatch):
    client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN})
    assert client.get("/api/io").status_code == 200
    real = web._time.time
    monkeypatch.setattr(web._time, "time", lambda: real() + config.HMI_ENGINEER_TIMEOUT_S + 5)
    assert client.get("/api/io").status_code == 403
    assert client.get("/api/hmi/role").get_json()["role"] == "operator"


def test_other_browser_stays_operator(client):
    client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN})
    other = web.app.test_client()                           # second tablet, own session
    assert other.get("/rfid").status_code == 302
