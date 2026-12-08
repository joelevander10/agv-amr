"""LocLink + rfid_processor over real UDP sockets on localhost, a fake sidecar on the other end."""
import asyncio
import socket
import time

import config
from core import loc_link
from core.wheel_odom import WheelPair
from drivers.loc_udp import LocEngine, LocLink
from rfid_processor import rfid_processor
from state import AMRState


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeEngine:
    def __init__(self):
        self.tags = []

    async def on_rfid_tag(self, tag):
        self.tags.append(tag)


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LOC_ODOM_PORT", free_port())
    monkeypatch.setattr(config, "LOC_POSE_PORT", free_port())
    monkeypatch.setattr(config, "LOC_ODOM_HZ", 100.0)

    async def scenario():
        state = AMRState()
        state.current_mode = "running"
        state.loc_engine = LocEngine(tags_file=str(tmp_path / "t.json"), mode="live")
        # the wheels: 0.5 m/s on both sides, kept fresh by a feeder task
        w = WheelPair(8192, 2 ** 32, timeout_s=0.3)
        state.wheels = w
        rad_per_s = 0.5 / (config.WHEEL_DIAMETER / 2)
        counts_per_s = rad_per_s * 8192 / (2 * 3.141592653589793)

        async def feed_wheels():
            t0 = time.monotonic()
            while True:
                t = time.monotonic()
                c = int((t - t0) * counts_per_s)
                w.feed("left", c, t)
                w.feed("right", c, t)
                await asyncio.sleep(0.01)

        # teach the twin directly (as three RFID passes would)
        for i in range(config.LOC_TAG_MIN_PASSES):
            state.loc_engine.table.teach("00CC", 5.0 + 0.005 * i, 0.0, 0.0, float(i))

        sidecar = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sidecar.bind(("127.0.0.1", config.LOC_ODOM_PORT))
        sidecar.setblocking(False)
        eng = FakeEngine()
        tasks = [asyncio.create_task(c) for c in (LocLink().run(state), rfid_processor(state, eng), feed_wheels())]
        await asyncio.sleep(0.2)
        odoms = 0
        for i in range(120):                       # the AGV drives 0 .. 6 m on the map
            x = i * 0.05
            sidecar.sendto(loc_link.pose(time.time(), x, 0.0, 0.0, 0.02, 0.02, 0.01, "READY", "kim2a_route"),
                           ("127.0.0.1", config.LOC_POSE_PORT))
            await asyncio.sleep(0.01)
            while True:
                try:
                    m = loc_link.decode(sidecar.recvfrom(2048)[0])
                    odoms += m["t"] == "odom"
                except BlockingIOError:
                    break
        await asyncio.sleep(0.1)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        sidecar.close()
        return eng.tags, odoms, state

    tags, odoms, state = asyncio.run(scenario())
    assert tags == ["00CC"], "the virtual twin fires once and reaches the sequence engine (live)"
    assert odoms > 50, "wheel odometry reaches the sidecar"
    assert state.loc["state"] == "READY" and state.loc["map"] == "kim2a_route"
    assert state.latest_rfid_tag == "00CC"
