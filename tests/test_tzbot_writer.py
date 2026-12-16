from conftest import engineer
import asyncio
import time

import pytest

import app.app as web
import config
from core import tzbot_writer as tw
from state import AMRState


def test_frame_matches_rfidtoolcom():
    assert tw.set_id_frame(172).hex().upper() == "AA510B0000000000AC00000000AC"
    with pytest.raises(tw.WriteError):
        tw.set_id_frame(-1)


class FakeSerial:
    """Answers the Set ID frame with the ack after `delay_writes` writes."""
    def __init__(self, delay_writes=2, answer=True):
        self.writes, self.delay, self.answer, self.out = [], delay_writes, answer, bytearray()

    def reset_input_buffer(self):
        pass

    def write(self, b):
        self.writes.append(bytes(b))
        if self.answer and len(self.writes) >= self.delay:
            self.out += bytes([0xAA, 0x53, 0x29, 0x01, 0x00]) + bytes(11)      # heartbeat noise first
            self.out += tw.ACK + b"\x00\xAC"

    def read(self, n):
        time.sleep(0.005)
        d, self.out = bytes(self.out[:n]), self.out[n:]
        return d

    def close(self):
        pass


def test_write_id_resends_until_ack():
    fs = FakeSerial(delay_writes=3)
    r = tw.write_id("fake", 115200, 172, serial_factory=lambda: fs)
    assert r["ok"] and r["tries"] == 3 and fs.writes[0] == tw.set_id_frame(172)


def test_write_id_no_answer():
    with pytest.raises(tw.WriteError):
        tw.write_id("fake", 115200, 172, timeout=0.3, serial_factory=lambda: FakeSerial(answer=False))


def test_any_baud_finds_the_readers_baud():
    """Reader on 9600 (TZBOT default; RS485 cannot do 115200): profile 115200 gets no answer."""
    tw._answered_baud.clear()
    tried = []

    def factory_for(b):
        tried.append(b)
        return FakeSerial(delay_writes=1, answer=(b == 9600))
    r = tw.write_id_any_baud("fake", 115200, 172, factory_for=factory_for)
    assert r["ok"] and r["baud"] == 9600 and tried[:2] == [115200, 9600]
    tried.clear()
    tw.write_id_any_baud("fake", 115200, 173, factory_for=factory_for)      # remembered: 9600 first
    assert tried == [9600]


def test_any_baud_no_answer_lists_rates():
    tw._answered_baud.clear()
    with pytest.raises(tw.WriteError) as e:
        tw.write_id_any_baud("fake", 115200, 172, factory_for=lambda b: FakeSerial(answer=False))
    assert "9600" in str(e.value) and "38400" in str(e.value)


@pytest.fixture
def client(monkeypatch):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    st = AMRState()
    st.current_mode = "manual"
    monkeypatch.setattr(config, "RFID_TYPE", "tzbot")
    monkeypatch.setattr(config, "RFID_TZBOT_ON_CAN", True)
    monkeypatch.setattr(web, "_state", st)
    web.app.testing = True
    yield engineer(web.app.test_client()), st
    loop.close()


def test_api_write(client, monkeypatch):
    c, st = client
    calls = []
    monkeypatch.setattr(tw, "find_port", lambda s: "/dev/ttyUSB0")
    monkeypatch.setattr(tw, "write_id_any_baud", lambda p, b, i, **k: calls.append((p, b, i)) or {"ok": True, "tries": 1, "ms": 12, "baud": b})
    # no tag under the reader -> refused unless forced
    st.tzbot_live = {"id": 0xAC, "strength": 0, "t": time.time()}
    r = c.post("/api/rfid/tzbot/write", json={"id": 171})
    assert r.status_code == 409 and r.get_json()["no_tag"]
    # tag under the reader -> written (not read back yet: the reader still shows 00AC)
    st.tzbot_live = {"id": 0xAC, "strength": 20, "t": time.time()}
    d = c.post("/api/rfid/tzbot/write", json={"id": 171}).get_json()
    assert d["ok"] and d["tag"] == "00AB" and not d["verified"] and calls == [("/dev/ttyUSB0", config.RFID_TZBOT_SERIAL_BAUD, 171)]
    # AGV running -> refused
    st.current_mode = "running"
    assert c.post("/api/rfid/tzbot/write", json={"id": 171}).status_code == 403
    info = c.get("/api/rfid/tzbot").get_json()
    assert info["enabled"] and info["live"]["tag"] == "00AC" and info["last_write"]["tag"] == "00AB"


def test_api_write_rs485_goes_through_the_driver(client, monkeypatch):
    from drivers import rfid_tzbot_serial as ts
    c, st = client
    monkeypatch.setattr(config, "RFID_TZBOT_ON_CAN", False)
    calls = []

    class Drv:
        port, baud, mode = "/dev/ttyUSB0", 38400, "broadcast"

        def write_id(self, i):
            calls.append(i)
            return {"ok": True, "tries": 2, "ms": 30, "baud": 38400}
    monkeypatch.setattr(ts, "_active", Drv())
    st.tzbot_live = {"id": 0xAC, "strength": 20, "t": time.time()}
    d = c.post("/api/rfid/tzbot/write", json={"id": 171}).get_json()
    assert d["ok"] and d["baud"] == 38400 and calls == [171]
    info = c.get("/api/rfid/tzbot").get_json()
    assert info["interface"] == config.RFID_TZBOT_INTERFACE and info["port"] == "/dev/ttyUSB0"
