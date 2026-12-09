import asyncio

import config
from core.sequence_engine import SequenceEngine
from state import AMRState


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def test_branch_sets_do8_and_merge_clears(monkeypatch):
    async def go():
        st = AMRState()
        st.current_mode = "running"
        eng = SequenceEngine(st, config.SEQUENCES)
        # CABANG 3 picked: the fork tag of another branch does nothing
        st.selected_fork_target = "point_3"
        await eng.on_rfid_tag("00AA")
        await asyncio.sleep(0.05)
        assert st.lidar_area == [False, False]
        await eng.on_rfid_tag("00AC")          # fork into CABANG 3
        await asyncio.sleep(0.05)
        in_branch = list(st.lidar_area)
        await eng.on_rfid_tag("00BB")          # merge back to the main line
        await asyncio.sleep(0.05)
        return in_branch, list(st.lidar_area)

    in_branch, after = _run(go())
    assert in_branch == [True, False]          # DO8 (lidar In1) ON in the branch
    assert after == [False, False]             # OFF after 00BB
    assert config.LIDAR_DO_AREA[0] == 8
