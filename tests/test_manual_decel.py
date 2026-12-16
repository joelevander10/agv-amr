"""MANUAL: jogs speed up at MANUAL_ACCEL_RATE, slow down at MANUAL_DECEL_RATE, then brake."""
import asyncio
import time

import config
import modes
import motion
from state import AMRState


def run_manual(monkeypatch, rate, script, accel=0.0, di=None):
    """script(state) is an async function that drives the jog commands."""
    monkeypatch.setattr(config, "MANUAL_DECEL_RATE", rate)
    monkeypatch.setattr(config, "MANUAL_ACCEL_RATE", accel)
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


def test_reverse_during_stop_ramp_goes_through_zero(monkeypatch):
    t = {}

    async def script(st):
        jog(st, "forward")
        await asyncio.sleep(0.1)
        st.web_manual_command = None
        await asyncio.sleep(0.3)
        t["again"] = time.perf_counter()
        jog(st, "reverse")
        await asyncio.sleep(1.2)
    calls = run_manual(monkeypatch, 0.5, script, accel=0.0)
    after = [c for c in calls if c[1] >= t["again"]]
    left = [c[2] for c in after if c[0] == "wheels"]
    assert left[0] >= 0                        # still slowing down forward first
    assert left[-1] < 0                        # then reverse
    assert not any(c[0] == "brake" for c in after)   # no brake jerk in between


def test_start_ramps_up(monkeypatch):
    t = {}

    async def script(st):
        t["press"] = time.perf_counter()
        jog(st, "forward")
        await asyncio.sleep(1.3)
    calls = run_manual(monkeypatch, 0.5, script, accel=0.5)
    full = motion.mps_to_rpm(config.MANUAL_TARGET_HIGH_SPEED)
    w = [c for c in calls if c[0] == "wheels"]
    speeds = [c[2] for c in w]
    assert speeds[0] < 0.1 * full and all(a <= b for a, b in zip(speeds, speeds[1:]))
    reach = next(c[1] for c in w if abs(c[2] - full) < 1e-6) - t["press"]
    assert abs(reach - config.MANUAL_TARGET_HIGH_SPEED / 0.5) < 0.25, reach
    assert abs(w[-1][2] - w[-1][3]) < 1e-6     # straight: both wheels equal


def test_curve_keeps_its_ratio_while_ramping(monkeypatch):
    async def script(st):
        jog(st, "fwd_left")
        await asyncio.sleep(0.4)
    calls = run_manual(monkeypatch, 0.5, script, accel=0.5)
    w = [c for c in calls if c[0] == "wheels"]
    want = config.MANUAL_TARGET_SLOW_SPEED / config.MANUAL_TARGET_HIGH_SPEED
    assert all(abs(c[2] / c[3] - want) < 1e-6 for c in w if c[3])


def test_pendant_jog_holds_between_di_frames(monkeypatch):
    """A held pendant button must not count as released between DI frames."""
    monkeypatch.setattr(config, "PENDANT_ENABLED", True)
    n = max(config.DI_FWD, config.DI_REV, config.DI_LEFT, config.DI_RIGHT) + 1

    async def script(st):
        frame = [False] * n
        frame[config.DI_FWD] = True
        for _ in range(6):                     # DI every 50 ms, manual loop every 10 ms
            st.di_queue.put_nowait(list(frame))
            await asyncio.sleep(0.05)
    calls = run_manual(monkeypatch, 0.5, script, accel=0.0)
    assert calls and not any(c[0] == "brake" for c in calls[1:])
