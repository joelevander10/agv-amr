"""TZBOT over RS485: broadcast / Modbus parsing, the reader driver and writing through it."""
import asyncio
import threading
import time

import pytest

import config
from core import tzbot_writer as tw
from drivers import rfid_tzbot_serial as ts
from state import AMRState


def bframe(tag_id, detect=True, strength=20, node=10):
    return bytes([0xAA, 0x53, 0x29, 0x01, node, 0 if detect else 1, strength]) + tag_id.to_bytes(4, "big") + bytes(4) + b"\xAE"


def test_parse_broadcast_with_noise_and_split():
    buf = bytearray(b"\x00\x11" + bframe(0xAC) + bframe(0xAB, detect=False, strength=0)[:9])
    out = ts.parse_broadcast(buf)
    assert [(s, st, i) for s, st, i, _ in out] == [(0, 20, 0xAC)]
    buf += bframe(0xAB, detect=False, strength=0)[9:]
    assert [(s, i) for s, _, i, _ in ts.parse_broadcast(buf)] == [(1, 0xAB)] and not buf


def test_modbus_request_and_response():
    req = ts.modbus_request(10)
    assert req[:6] == bytes([10, 4, 0x03, 0xE8, 0, 11])
    c = ts.crc16_modbus(req[:6]); assert req[6:] == bytes([c & 0xFF, c >> 8])
    regs = [0, 0, 22, 0, 0, 0, 0xAC, 0, 0, 0, 0]
    body = bytes([10, 4, 22]) + b"".join(r.to_bytes(2, "big") for r in regs)
    c = ts.crc16_modbus(body)
    buf = bytearray(b"\xFF" + body + bytes([c & 0xFF, c >> 8]))
    assert ts.parse_modbus(buf, 10)[:3] == (0, 22, 0xAC)


class FakeReader:
    """A TZBOT in RS485 broadcast at `baud`; answers Set ID with the ACK."""
    def __init__(self, port, baud, real_baud=38400, frames=None):
        self.ok = baud == real_baud
        self.frames = frames
        self.out = bytearray()
        self.written = []
        self.t = 0

    def read(self, n):
        time.sleep(0.005)
        if self.ok:
            self.out += self.frames()
        else:
            self.out += b"\x55\x13"                  # garbage at the wrong baud
        d, self.out = bytes(self.out[:n]), self.out[n:]
        return d

    def write(self, b):
        self.written.append(bytes(b))
        if self.ok and bytes(b) == tw.set_id_frame(0xAB):
            self.out += tw.ACK + b"\x00\xAC"

    def close(self):
        pass


def test_driver_reads_tags_finds_baud_and_writes(monkeypatch):
    monkeypatch.setattr(config, "RFID_TZBOT_SERIAL_BAUD", 115200)   # wrong on purpose
    monkeypatch.setattr(config, "RFID_TZBOT_RS485_MODE", "broadcast")
    monkeypatch.setattr(tw, "find_port", lambda s: "/dev/ttyUSB0")
    tw._answered_baud.clear()
    under = {"tag": 0xAC}
    opened = []

    def factory(port, baud):
        opened.append(baud)
        return FakeReader(port, baud, frames=lambda: bframe(under["tag"], detect=under["tag"] is not None and True))
    drv = ts.TzbotSerialReader(serial_factory=factory)

    async def go():
        st = AMRState()
        task = asyncio.create_task(drv.run(st))
        tag = await asyncio.wait_for(st.rfid_queue.get(), 5.0)
        assert tag == "00AC" and drv.baud == 38400 and opened[0] == 115200
        r = await asyncio.get_running_loop().run_in_executor(None, drv.write_id, 0xAB)
        assert r["ok"] and r["baud"] == 38400
        assert st.tzbot_live["id"] == 0xAC and st.tzbot_live["strength"] == 20
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    assert ts.active() is None


def test_write_without_link_is_refused():
    drv = ts.TzbotSerialReader(serial_factory=lambda p, b: None)
    with pytest.raises(tw.WriteError):
        drv.write_id(0xAB)


def test_stale_id_with_state_0_and_no_strength_is_not_a_tag(monkeypatch):
    """AGV1's reader: STATE 0 even with no tag; strength 0 must mean no tag."""
    monkeypatch.setattr(config, "RFID_TZBOT_RS485_MODE", "broadcast")
    monkeypatch.setattr(tw, "find_port", lambda s: "/dev/ttyUSB0")
    tw._answered_baud.clear()
    seq = {"n": 0}

    def frames():
        seq["n"] += 1
        return bframe(0x0000, detect=True, strength=0) if seq["n"] < 40 else bframe(0xAC, detect=True, strength=18)
    drv = ts.TzbotSerialReader(serial_factory=lambda p, b: FakeReader(p, b, real_baud=b, frames=frames))

    async def go():
        st = AMRState()
        task = asyncio.create_task(drv.run(st))
        tag = await asyncio.wait_for(st.rfid_queue.get(), 5.0)
        assert tag == "00AC"                   # never the stale 0000
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())


def test_auto_falls_back_to_can_and_returns_to_rs485(monkeypatch):
    """No RS485 adapter -> 2 failed tries -> CAN; adapter back -> RS485 again."""
    monkeypatch.setattr(config, "RFID_TZBOT_RS485_TRIES", 2)
    monkeypatch.setattr(config, "RFID_TZBOT_RS485_MODE", "broadcast")
    monkeypatch.setattr(config, "RFID_TZBOT_NODE", 4)
    tw._answered_baud.clear()
    adapter = {"there": False}
    monkeypatch.setattr(tw, "find_port", lambda s: "/dev/ttyUSB0" if adapter["there"] else None)
    drv = ts.TzbotAutoReader()
    drv.rs._factory = lambda p, b: FakeReader(p, b, real_baud=b, frames=lambda: bframe(0xAB, strength=15))

    async def can_frames(st, stop):
        n = 0
        while not stop.is_set():
            n += 1
            st.tzbot_frames.put_nowait((time.monotonic(), 0x184, bytes([0, 0, 0, 0xAC])))
            st.tzbot_frames.put_nowait((time.monotonic(), 0x284, bytes([20])))
            st.tzbot_frames.put_nowait((time.monotonic(), 0x384, n.to_bytes(4, "big")))
            await asyncio.sleep(0.01)

    async def go():
        st = AMRState()
        stop = asyncio.Event()
        feeder = asyncio.create_task(can_frames(st, stop))
        task = asyncio.create_task(drv.run(st))
        assert drv.iface == "rs485"                       # RS485 first
        t0 = time.monotonic()
        tag = await asyncio.wait_for(st.rfid_queue.get(), 6.0)
        assert tag == "00AC" and drv.iface == "can" and st.tzbot_iface == "can"
        assert 0.8 < time.monotonic() - t0 < 4.0          # after the retry (1 s later), not at once
        assert drv.get_health()["detail"].endswith("CAN")
        adapter["there"] = True                           # RS485 adapter plugged in again
        for _ in range(100):
            await asyncio.sleep(0.1)
            if drv.iface == "rs485":
                break
        assert drv.iface == "rs485"
        while not st.rfid_queue.empty():
            st.rfid_queue.get_nowait()
        assert await asyncio.wait_for(st.rfid_queue.get(), 3.0) == "00AB"   # RS485 tags now
        stop.set()
        task.cancel()
        await asyncio.gather(task, feeder, return_exceptions=True)
    asyncio.run(go())
