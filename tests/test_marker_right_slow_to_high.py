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


def test_right_marker_1s_at_slow_goes_high():
    assert _speed_after("SLOW", "right_only", 0.5) == "SLOW"    # not long enough yet
    assert _speed_after("SLOW", "right_only", 1.0) == "HIGH"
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
