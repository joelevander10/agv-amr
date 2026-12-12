import asyncio
import time

import config
from core.rfid_monitor import RfidMonitor
from drivers.rfid_tzbot import TzbotRFIDReader, candidate_ids, is_tzbot_payload, parse_frame, tag_string
from state import AMRState


def f1(strength, tag_id):
    return bytes([1, 0, 0, strength]) + tag_id.to_bytes(4, "big")


def f2(strength):
    return bytes([2, 0, 0, strength, 0, 0, 0, 0])


def test_payload_and_ids():
    assert is_tzbot_payload(f1(20, 0xAC)) and is_tzbot_payload(f2(0))
    assert not is_tzbot_payload(bytes([0x10, 0, 0x20, 0, 0x01, 0, 0, 0]))      # MGS1600-like frame
    assert parse_frame(f1(24, 0x000000AC)) == (1, 24, 0xAC)
    assert tag_string(0x123400AC) == "00AC"
    ids = candidate_ids(4)
    assert {0x004, 0x184, 0x284, 0x584} <= ids and 0x186 not in ids
    assert candidate_ids(4, 0x184) == {0x184}


def test_driver_tags_strength_and_lock(monkeypatch):
    monkeypatch.setattr(config, "RFID_TZBOT_EMIT_S", 0.05)

    async def go():
        st = AMRState()
        st.rfid_monitor = RfidMonitor(pass_gap_s=0.5)
        drv = TzbotRFIDReader()
        task = asyncio.create_task(drv.run(st))
        put = lambda cid, d: st.tzbot_frames.put_nowait((time.monotonic(), cid, d))
        put(0x284, f2(0))                          # frame 02 first, on its own ID: no lock on it
        for _ in range(5):                         # no tag: last ID 00AA with strength 0 -> ignored
            put(0x184, f1(0, 0xAA)); put(0x184, f2(0))
            await asyncio.sleep(0.01)
        put(0x004, f1(20, 0xBB))                   # other ID after the lock -> ignored
        for _ in range(12):                        # tag 00AC under the reader for ~0.12 s
            put(0x184, f1(22, 0xAC)); put(0x184, f2(22))
            await asyncio.sleep(0.01)
        for _ in range(40):                        # gone
            put(0x184, f1(0, 0xAC)); put(0x184, f2(0))
            await asyncio.sleep(0.01)
        task.cancel()
        tags = []
        while not st.rfid_queue.empty():
            tags.append(st.rfid_queue.get_nowait())
        st.rfid_monitor.tick(time.monotonic() + 2)
        return drv, tags, st.rfid_monitor

    loop = asyncio.new_event_loop()
    try:
        drv, tags, mon = loop.run_until_complete(go())
    finally:
        loop.close()
    assert drv.can_id == 0x184
    assert set(tags) == {"00AC"} and 2 <= len(tags) <= 4          # throttled to one per 50 ms
    assert drv.get_health()["last_rx"] > time.time() - 5           # frames keep the watchdog happy
    p = mon.recent_passes()[0]
    assert p["tag"] == "00AC" and p["reads"] == 12 and p["rssi_best"] == 22
    assert mon.connected and mon.rssi_unit == "dBm"                # main.py sets "/28"
