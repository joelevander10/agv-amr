"""Tag 001C: MEDIUM with the MEDIUM CURVE gains until the next speed change."""
import asyncio

import config
import modes
from core.sequence_engine import SequenceEngine
from state import AMRState


def test_001c_uses_curve_gains_then_0015_calm(monkeypatch):
    monkeypatch.setattr(config, "NAV_ENABLED", True)

    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "HIGH"
        eng = SequenceEngine(st, config.SEQUENCES)
        await eng.on_rfid_tag("001C")
        await asyncio.sleep(0.05)
        assert st.speed_mode == "MEDIUM" and st.curve_gains
        g = modes._mode_gains(st.speed_mode, st.curve_gains)
        assert g[:3] == (config.KP_MEDIUM_CURVE, config.TD_MEDIUM_CURVE, config.N_MEDIUM_CURVE)
        await asyncio.sleep(0.05)
        await eng.on_rfid_tag("0015")                  # straight after the curve
        await asyncio.sleep(0.05)
        assert st.speed_mode == "MEDIUM" and not st.curve_gains
        g = modes._mode_gains(st.speed_mode, st.curve_gains)
        assert g[:3] == (config.KP_MEDIUM, config.TD_MEDIUM, config.N_MEDIUM)
    asyncio.run(go())


def test_profile_values():
    assert (config.KP_MEDIUM, config.TD_MEDIUM) != (config.KP_MEDIUM_CURVE, config.TD_MEDIUM_CURVE)
    assert modes._mode_gains("HIGH", True)[:2] == (config.KP, config.TD)   # curve flag only matters at MEDIUM


def test_medium_marker_rules_do_not_act_in_a_medium_curve(monkeypatch):
    monkeypatch.setattr(config, "NAV_ENABLED", True)

    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "HIGH"
        eng = SequenceEngine(st, config.SEQUENCES)
        await eng.on_rfid_tag("001C")                  # MEDIUM curve
        await asyncio.sleep(0.05)
        await eng.on_marker("right_only", held_s=0.6)  # would be MEDIUM -> SLOW
        await eng.on_marker("left_only", held_s=0.6)   # would be MEDIUM -> HIGH
        await asyncio.sleep(0.05)
        assert st.speed_mode == "MEDIUM" and st.curve_gains
        await eng.on_rfid_tag("0015")                  # straight MEDIUM again
        await asyncio.sleep(0.05)
        await eng.on_marker("right_only", held_s=0.6)
        await asyncio.sleep(0.05)
        assert st.speed_mode == "SLOW"                 # marker rule acts on the straight
    asyncio.run(go())
