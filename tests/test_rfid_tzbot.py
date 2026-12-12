import asyncio
import time

import config
from core.rfid_monitor import RfidMonitor
from drivers.rfid_tzbot import TzbotRFIDReader, pdo_ids, tag_string
from state import AMRState


def test_ids_and_tag():
    assert pdo_ids(4) == {0x184: "id", 0x284: "strength", 0x384: "count"}
    assert tag_string(0x123400AC) == "00AC"


def test_driver_bench_sequence(monkeypatch):
    """Frames as measured on the bench: 0x184 ID, 0x284 strength, 0x384 counter."""
    monkeypatch.setattr(config, "RFID_TZBOT_EMIT_S", 0.05)
    monkeypatch.setattr(config, "RFID_TZBOT_NODE", 4)

    async def go():
        st = AMRState()
        st.rfid_monitor = RfidMonitor(pass_gap_s=0.5)
        drv = TzbotRFIDReader()
        task = asyncio.create_task(drv.run(st))

        def cycle(tag_id, strength, count):
            # order as on the bench (--all): strength, counter, ID - so the first
            # strength of a new tag comes before its ID frame
            for cid, d in ((0x284, bytes([strength])), (0x384, count.to_bytes(4, "big")),
                           (0x184, tag_id.to_bytes(4, "big"))):
                st.tzbot_frames.put_nowait((time.monotonic(), cid, d))

        for _ in range(10):                        # no tag: last ID 00AC, strength 0 -> nothing
            cycle(0xAC, 0, 7)
            await asyncio.sleep(0.01)
        first = True
        for s in (4, 8, 12, 16, 20, 24, 20, 0, 4, 12, 8):   # new tag 00AB (with a short dip to 0)
            if first:                              # its first strength still comes with the OLD ID frame order
                st.tzbot_frames.put_nowait((time.monotonic(), 0x284, bytes([s])))
                st.tzbot_frames.put_nowait((time.monotonic(), 0x384, (8).to_bytes(4, "big")))
                st.tzbot_frames.put_nowait((time.monotonic(), 0x184, (0xAB).to_bytes(4, "big")))
                first = False
            else:
                cycle(0xAB, s, 8)
            await asyncio.sleep(0.02)
        for _ in range(30):                        # gone
            cycle(0xAB, 0, 8)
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
    assert set(tags) == {"00AB"} and 3 <= len(tags) <= 6        # never the stale 00AC; throttled
    assert drv.count == 8
    assert drv.get_health()["last_rx"] > time.time() - 5
    passes = mon.recent_passes()
    assert len(passes) == 1 and passes[0]["tag"] == "00AB" and passes[0]["reads"] == 8   # 1st frame + 1st after the dip wait for the ID
    assert passes[0]["rssi_best"] == 24
