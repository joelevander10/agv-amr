"""LocEngine with the real profile's settings: teaching from RFID reads, modes, map loss."""
import pytest

import config
from drivers.loc_udp import LocEngine


def pose(x, state="READY", m="kim2a_route", y=0.0, yaw=0.0):
    return {"t": "pose", "stamp": 0.0, "x": x, "y": y, "yaw": yaw, "sx": 0.02, "sy": 0.02, "syaw": 0.01,
            "state": state, "map": m, "detail": ""}


@pytest.fixture
def eng(tmp_path):
    return LocEngine(tags_file=str(tmp_path / "tags.json"), mode="shadow")


def lap(eng, t0, read_at=5.0, v=0.5, state="READY", m="kim2a_route", read=True):
    """Drive 0..10 m; the RFID reader sees tag 00CC at read_at. Returns (fired, decisions)."""
    fired, decisions = [], []
    t = t0
    for i in range(201):
        x = i * 0.05
        t += 0.1
        fired += [tw.tag for tw in eng.on_pose(pose(x, state, m), t, v, True)]
        if read and abs(x - read_at) < 1e-9:
            decisions.append(eng.on_tag_event("rfid", "00CC", t, v))
    return fired, decisions, t


def test_shadow_teaches_then_logs_virtual(eng):
    t = 0.0
    for _ in range(config.LOC_TAG_MIN_PASSES):
        fired, dec, t = lap(eng, t)
        assert all(d[0] for d in dec)                    # RFID acts in shadow
    tw = eng.table.find("00CC", 0.0)
    assert tw.passes == config.LOC_TAG_MIN_PASSES and tw.x == pytest.approx(5.0, abs=0.06)
    fired, dec, t = lap(eng, t)
    assert fired == ["00CC"]                             # the virtual twin fires...
    act, why = eng.on_tag_event("map", "00CC", t, 0.5)
    assert not act and "shadow" in why                   # ...but only acts in backup/live
    assert eng.stats.summary()[0]["n"] >= 1


def test_live_map_decides_and_rfid_falls_back_when_lost(eng):
    t = 0.0
    for _ in range(config.LOC_TAG_MIN_PASSES):
        _, _, t = lap(eng, t)
    eng.set_mode("live")
    _, dec, t = lap(eng, t, read=True)
    assert dec and not dec[0][0]                         # twin ready + map READY: RFID logged only
    _, dec, t = lap(eng, t, state="LOST")
    assert dec and dec[0][0] and "map not READY" in dec[0][1]


def test_map_change_disables_twins(eng):
    t = 0.0
    for _ in range(config.LOC_TAG_MIN_PASSES):
        _, _, t = lap(eng, t)
    fired, _, t = lap(eng, t, m="other_map", read=False)
    assert fired == [] and eng.map_mismatch
    eng.clear()
    assert not eng.map_mismatch and eng.table.all() == []


def test_save_and_reload(eng, tmp_path):
    t = 0.0
    for _ in range(2):
        _, _, t = lap(eng, t)
    eng.save()
    again = LocEngine(tags_file=eng.tags_file)
    assert again.table.find("00CC", 0.0).passes == 2


def test_no_teaching_while_standing(eng):
    eng.on_pose(pose(5.0), 1.0, 0.0, False)
    eng.on_tag_event("rfid", "00CC", 1.0, 0.0)
    assert eng.table.all() == []
