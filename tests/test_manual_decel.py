"""MANUAL: releasing a jog slows down at MANUAL_DECEL_RATE, then brakes."""
import asyncio
import time

import config
import modes
import motion
from state import AMRState


def run_manual(monkeypatch, rate, script):
    """script(state) is an async function that drives the jog commands."""
    monkeypatch.setattr(config, "MANUAL_DECEL_RATE", rate)
    monkeypatch.setattr(config, "LIDAR_IN_MANUAL", False)
    calls = []

    async def wheels(state, l, r):
        calls.append(("wheels", time.perf_counter(), l, r))

    async def brake(state):
        calls.append(("brake", time.perf_counter()))
    monkeypatch.setattr(motion, "set_wheels", wheels)
    monkeypatch.setattr(motion, "set_brake", brake)

    async def go():
        st = AMRState()
        task = asyncio.create_task(modes.manual_mode(st))
        await script(st)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    return calls


def jog(st, cmd):
    st.web_manual_command = cmd
    st.web_manual_expire = time.time() + 10


def test_release_ramps_down_then_brakes(monkeypatch):
    t = {}

    async def script(st):
        jog(st, "forward")
        await asyncio.sleep(0.15)
        t["release"] = time.perf_counter()
        jog(st, None)
        st.web_manual_command = None
        await asyncio.sleep(1.4)
    calls = run_manual(monkeypatch, 0.5, script)
    full = motion.mps_to_rpm(config.MANUAL_TARGET_HIGH_SPEED)
    after = [c for c in calls if c[1] >= t["release"]]
    speeds = [c[2] for c in after if c[0] == "wheels"]
    assert len(speeds) > 20 and all(a >= b for a, b in zip(speeds, speeds[1:]))     # smooth, decreasing
    assert 0 < speeds[0] < full
    brakes = [c for c in after if c[0] == "brake"]
    assert len(brakes) == 1
    stop_s = brakes[0][1] - t["release"]
    expect = config.MANUAL_TARGET_HIGH_SPEED / 0.5                                  # v / a
    assert abs(stop_s - expect) < 0.25, stop_s


def test_rate_zero_brakes_at_once(monkeypatch):
    t = {}

    async def script(st):
        jog(st, "forward")
        await asyncio.sleep(0.1)
        t["release"] = time.perf_counter()
        st.web_manual_command = None
        await asyncio.sleep(0.2)
    calls = run_manual(monkeypatch, 0.0, script)
    after = [c for c in calls if c[1] >= t["release"]]
    assert after and after[0][0] == "brake" and after[0][1] - t["release"] < 0.05


def test_new_jog_during_ramp_drives_at_once(monkeypatch):
    t = {}

    async def script(st):
        jog(st, "forward")
        await asyncio.sleep(0.1)
        st.web_manual_command = None
        await asyncio.sleep(0.3)
        t["again"] = time.perf_counter()
        jog(st, "reverse")
        await asyncio.sleep(0.1)
    calls = run_manual(monkeypatch, 0.5, script)
    after = [c for c in calls if c[1] >= t["again"]]
    assert after[0][0] == "wheels" and after[0][2] < 0 and after[0][1] - t["again"] < 0.05
    assert not any(c[0] == "brake" for c in after)
