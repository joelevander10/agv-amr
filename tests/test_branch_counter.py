import asyncio

import config
from core.branch_counter import BranchCounter
from core.sequence_engine import SequenceEngine
from state import AMRState

COUNT = {f"point_{i}": i + 1 for i in range(1, 13)}
TAGS = {f"00{x}": f"point_{i}" for i, x in enumerate(
    ["AA", "AB", "AC", "AD", "AE", "AF", "B0", "B1", "B2", "B3", "B4", "B5"], start=1)}


def test_count_takes_picked_branch_once():
    b = BranchCounter(COUNT, TAGS)
    b.reset(valid=True)
    assert b.on_pair("point_3") is None        # 1: HIGH -> MEDIUM
    assert b.on_pair("point_3") is None        # 2: fork 1
    assert b.on_pair("point_3") is None        # 3: fork 2
    assert b.on_pair("point_3") == "point_3"   # 4: fork 3 -> take it
    assert b.on_pair("point_3") is None        # later forks: nothing
    assert b.status()["by"] == "marker"


def test_missed_marker_corrected_by_fork_tag():
    b = BranchCounter(COUNT, TAGS)
    b.reset(valid=True)
    b.on_pair("point_4")                        # 1
    # pair before fork 1 missed; the fork 1 tag (not picked) is read
    b.on_tag("00AA", "point_4")
    assert b.count == 2
    assert b.on_pair("point_4") is None         # 3: fork 2
    assert b.on_pair("point_4") is None         # 4: fork 3
    assert b.on_pair("point_4") == "point_4"    # 5: fork 4


def test_not_trusted_after_mid_route_start_until_fork_tag():
    b = BranchCounter(COUNT, TAGS)
    b.reset(valid=False)
    assert b.on_pair("point_1") is None and b.on_pair("point_1") is None
    b.on_tag("00AA", "point_2")                 # fork 1 tag -> count 2, trusted
    assert b.valid and b.on_pair("point_2") == "point_2"


def test_tag_of_picked_fork_stops_marker_branching():
    b = BranchCounter(COUNT, TAGS)
    b.reset(valid=True)
    b.on_pair("point_1")
    b.on_tag("00AA", "point_1")                 # tag read first
    assert b.status()["by"] == "tag"
    assert b.on_pair("point_1") is None


def test_homepost_tag_makes_count_valid():
    b = BranchCounter(COUNT, TAGS)
    b.reset(valid=False)
    b.on_tag("0000", None)
    assert b.valid


def test_engine_takes_branch_on_marker_and_skips_tag_after():
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "HIGH"
        st.selected_fork_target = "point_2"
        eng = SequenceEngine(st, config.SEQUENCES)
        eng.reset_branch(True)
        for _ in range(3):                      # pairs 1, 2, 3 (3 = fork 2)
            await eng.on_marker("both", held_s=0.0)
            await eng.on_marker_pair()
            await asyncio.sleep(0.05)
        r = (st.speed_mode, st.track_follow, list(st.lidar_area), dict(st.branch_status))
        await eng.on_rfid_tag("00AB")           # the fork tag read afterwards
        await asyncio.sleep(0.05)
        return r
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        speed, track, area, bs = loop.run_until_complete(go())
    finally:
        loop.close()
    assert speed == "SLOW" and track == "right" and area == [True, False]
    assert bs["count"] == 3 and bs["taken"] == "point_2" and bs["by"] == "marker"
    assert config.BRANCH_MARKER_ENABLED


def test_fork_slow_wins_when_pair_is_also_high_to_medium():
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.selected_fork_target = "point_1"
        eng = SequenceEngine(st, config.SEQUENCES)
        eng.reset_branch(True)
        st.speed_mode = "HIGH"
        await eng.on_marker("both", held_s=0.0); await eng.on_marker_pair()   # 1
        await asyncio.sleep(0.05)
        st.speed_mode = "HIGH"                   # back to HIGH before fork 1
        await eng.on_marker("both", held_s=0.0); await eng.on_marker_pair()   # 2 = fork 1
        await asyncio.sleep(0.05)
        return st.speed_mode, st.track_follow
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        assert loop.run_until_complete(go()) == ("SLOW", "right")
    finally:
        loop.close()
