from conftest import engineer
import asyncio

import config


def _client(monkeypatch, mode):
    import app.app as web
    from state import AMRState
    st = AMRState()
    st.current_mode = mode
    monkeypatch.setattr(web, "_state", st)
    web.app.testing = True
    return st, engineer(web.app.test_client())


def test_force_on_off_auto_and_release(monkeypatch):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        st, c = _client(monkeypatch, "manual")
        st.set_do(15, True)                       # controller wants the horn ON
        assert c.post("/api/io/do", json={"ch": 3, "value": True}).status_code == 200
        assert c.post("/api/io/do", json={"ch": 15, "value": False}).status_code == 200
        d = c.get("/api/io").get_json()
        assert d["do_force"] == {"3": True, "15": False} and d["force_allowed"]
        assert d["do_cmd"][15] is True
        assert c.get("/api/state").get_json()["agv"]["do_forced"] == [[3, True], [15, False]]
        # AUTO: back to the controller; a never-set channel goes back OFF
        c.post("/api/io/do", json={"ch": 3, "value": None})
        assert 3 not in st.do_force and st.do_setpoints[3] is False
        c.post("/api/io/do", json={"release_all": True})
        assert st.do_force == {} and st.do_setpoints[15] is True
        # bad input
        assert c.post("/api/io/do", json={"ch": 99, "value": True}).status_code == 400
        assert c.post("/api/io/do", json={"ch": 1, "value": "on"}).status_code == 400
    finally:
        loop.close()


def test_force_refused_while_running(monkeypatch):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        st, c = _client(monkeypatch, "running")
        r = c.post("/api/io/do", json={"ch": 3, "value": True})
        assert r.status_code == 403 and st.do_force == {}
        assert c.get("/api/io").get_json()["force_allowed"] is False
    finally:
        loop.close()


def test_do_writer_applies_force(monkeypatch):
    from drivers import modbus_do
    from state import AMRState
    written = {}

    class FakeClient:
        connected = True
        def __init__(self, *a, **k): pass
        async def connect(self): pass
        def close(self): pass
        async def write_coil(self, address, value, device_id):
            written[address - config.DO_BASE] = value

    monkeypatch.setattr(modbus_do, "AsyncModbusTcpClient", FakeClient)

    async def go():
        st = AMRState()
        st.set_do(14, True)
        st.do_force = {14: False, 5: True}
        task = asyncio.ensure_future(modbus_do.DOWriter().run(st))
        await asyncio.sleep(0.05)
        task.cancel()
        return st

    loop = asyncio.new_event_loop()
    try:
        st = loop.run_until_complete(go())
    finally:
        loop.close()
    assert written[14] is False and written[5] is True
    assert st.latest_do[14] is False
