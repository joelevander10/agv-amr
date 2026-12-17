"""A tag read whose sequence does not run says why in the normal (INFO) log."""
import asyncio
import logging

import config
from core.sequence_engine import SequenceEngine
from state import AMRState


def _engine(st):
    return SequenceEngine(st, config.SEQUENCES)


def test_slow_tag_ignored_reasons_are_logged(caplog, monkeypatch):
    monkeypatch.setattr(config, "NAV_ENABLED", True)

    async def go():
        st = AMRState()
        eng = _engine(st)
        caplog.set_level(logging.INFO, logger="core.sequence_engine")
        st.current_mode = "armed"
        await eng.on_rfid_tag("0014")
        assert "tag 0014: 'speed_zone_slow' NOT run — mode is armed, needs running" in caplog.text
        st.current_mode = "running"
        eng._active_sequence = "trolley_load_01"
        await eng.on_rfid_tag("0014")
        assert "sequence 'trolley_load_01' is still running" in caplog.text
        eng._active_sequence = None
        st.speed_mode = "HIGH"
        await eng.on_rfid_tag("0014")
        await asyncio.sleep(0.05)
        assert st.speed_mode == "SLOW"
        monkeypatch.setattr(config, "NAV_ENABLED", False)
        await eng.on_rfid_tag("0014")
        assert "RFID navigation (NAV) is switched OFF on PARAMS" in caplog.text
    asyncio.run(go())
