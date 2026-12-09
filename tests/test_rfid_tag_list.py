import asyncio

from core.sequence_engine import SequenceEngine
from state import AMRState

SEQ = [{
    "name": "fork_to_point3", "category": "navigation",
    "trigger": {"type": "rfid", "rfid_tag": ["00AC", "00DC"], "requires_target": "point_3"},
    "actions": [{"type": "set_track", "side": "right"}, {"type": "set_speed", "speed": "SLOW", "corner": False}],
    "cooldown_s": 5.0, "requires_mode": "running",
}]


def _run(tags, target="point_3"):
    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "MEDIUM"
        st.selected_fork_target = target
        eng = SequenceEngine(st, SEQ)
        for t in tags:
            await eng.on_rfid_tag(t)
            await asyncio.sleep(0.05)
        return st.track_follow, st.speed_mode
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(go())
    finally:
        loop.close()


def test_either_tag_takes_the_branch():
    assert _run(["00AC"]) == ("right", "SLOW")
    assert _run(["00DC"]) == ("right", "SLOW")        # first tag missed, second read
    assert _run(["00AC", "00DC"]) == ("right", "SLOW")


def test_other_cabang_ignores_both_tags():
    assert _run(["00AC", "00DC"], target="point_1") == ("left", "MEDIUM")


def test_target_map_accepts_lists(monkeypatch):
    import config
    import rfid_processor
    monkeypatch.setattr(config, "SEQUENCES", SEQ)
    m = rfid_processor._build_target_map()
    assert m == {"00AC": "point_3", "00DC": "point_3"}
