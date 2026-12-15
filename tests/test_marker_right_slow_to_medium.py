import asyncio

import config
from core.sequence_engine import SequenceEngine
from state import AMRState


def _speed_after(start_speed, pattern, held):
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = start_speed
        eng = SequenceEngine(st, config.SEQUENCES)
        await eng.on_marker(pattern, held_s=held)
        await asyncio.sleep(0.05)
        return st.speed_mode
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(go())
    finally:
        loop.close()


def test_right_marker_1s_at_slow_goes_medium():
    assert _speed_after("SLOW", "right_only", 0.3) == "SLOW"    # not long enough yet (hold 0.5 s)
    assert _speed_after("SLOW", "right_only", 0.5) == "MEDIUM"
    assert _speed_after("SLOW", "left_only", 1.0) == "SLOW"     # left marker: nothing at SLOW
    assert _speed_after("MEDIUM", "right_only", 0.6) == "SLOW"  # existing MEDIUM -> SLOW unchanged
    assert _speed_after("HIGH", "right_only", 1.0) == "HIGH"


def test_on_marker_reports_fired():
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "MEDIUM"
        eng = SequenceEngine(st, config.SEQUENCES)
        a = await eng.on_marker("right_only", held_s=0.2)     # too short
        b = await eng.on_marker("right_only", held_s=0.6)     # MEDIUM -> SLOW fires
        await asyncio.sleep(0.05)
        return a, b, st.speed_mode
    loop = asyncio.new_event_loop()
    try:
        a, b, sp = loop.run_until_complete(go())
    finally:
        loop.close()
    assert a is False and b is True and sp == "SLOW"


def test_one_strip_one_action_no_ping_pong():
    """A long RIGHT strip: MEDIUM -> SLOW at 0.5 s; the same strip must not then
    switch SLOW -> MEDIUM at 1 s (auto_mode ignores a strip once it fired)."""
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "MEDIUM"
        eng = SequenceEngine(st, config.SEQUENCES)
        used = False
        for held in (0.2, 0.5, 0.8, 1.0, 1.3, 1.6):     # what auto_mode does per frame
            if not used and await eng.on_marker("right_only", held_s=held):
                used = True
            await asyncio.sleep(0.02)
        return st.speed_mode
    loop = asyncio.new_event_loop()
    try:
        assert loop.run_until_complete(go()) == "SLOW"
    finally:
        loop.close()


def test_right_marker_at_slow_resets_lidar_area_and_selects_left_track():
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "SLOW"
        st.lidar_area = [True, False]
        eng = SequenceEngine(st, config.SEQUENCES)
        await eng.on_marker("right_only", held_s=0.5)
        await asyncio.sleep(0.05)
        return st.speed_mode, list(st.lidar_area), st.track_set_seq
    loop = asyncio.new_event_loop()
    try:
        sp, area, seq = loop.run_until_complete(go())
    finally:
        loop.close()
    assert sp == "MEDIUM" and area == [False, False] and seq >= 1
