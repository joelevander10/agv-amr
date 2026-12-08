import math

import pytest

from core.virtual_tags import Arbiter, ShadowStats, TagTable, Trigger, along_lateral


def taught(tag="00CC", x=5.0, y=0.0, yaw=0.0, n=3, jitter=0.01):
    tbl = TagTable()
    for i in range(n):
        tbl.teach(tag, x + (i - 1) * jitter, y, yaw, float(i))
    return tbl


def drive(trig, tbl, xs, y=0.0, yaw=0.0):
    fired = []
    for x in xs:
        fired += [tw.tag for tw in trig.update(tbl, x, y, yaw)]
    return fired


def test_along_lateral():
    a, l = along_lateral(6.0, 0.5, 5.0, 0.0, 0.0)
    assert a == pytest.approx(1.0) and l == pytest.approx(0.5)
    a, l = along_lateral(5.0, 1.0, 5.0, 0.0, math.pi / 2)
    assert a == pytest.approx(1.0) and l == pytest.approx(0.0, abs=1e-9)


def test_teach_averages_and_readiness():
    tbl = taught()
    tw = tbl.find("00CC", 0.0)
    assert tw.passes == 3 and tw.x == pytest.approx(5.0) and tw.spread_m == pytest.approx(0.01)
    assert tw.ready(3, 0.10) and not tw.ready(4, 0.10)


def test_two_directions_two_twins():
    tbl = taught()
    tbl.teach("00CC", 5.0, 0.0, math.pi, 9.0)
    assert len(tbl.twins["00CC"]) == 2
    assert tbl.find("00CC", math.pi - 0.1).passes == 1


def test_outlier_not_averaged():
    tbl = taught()
    tw, ok = tbl.teach("00CC", 6.0, 0.0, 0.0, 9.0)
    assert not ok and tw.outliers == 1 and tw.x == pytest.approx(5.0)


def test_fires_once_per_pass_and_rearms():
    tbl, trig = taught(), Trigger()
    xs = [i * 0.05 for i in range(0, 200)]          # 0 .. 10 m through the twin at 5 m
    assert drive(trig, tbl, xs) == ["00CC"]
    assert drive(trig, tbl, xs) == ["00CC"]          # next lap


def test_no_fire_beside_or_against():
    tbl, trig = taught(), Trigger(lateral_m=0.3)
    assert drive(trig, tbl, [i * 0.05 for i in range(200)], y=0.6) == []
    assert drive(Trigger(), tbl, [10 - i * 0.05 for i in range(200)], yaw=math.pi) == []


def test_not_ready_twin_never_fires():
    tbl, trig = taught(n=2), Trigger(min_passes=3)
    assert drive(trig, tbl, [i * 0.05 for i in range(200)]) == []


def test_pose_jump_small_fires_big_is_a_miss():
    tbl = taught()
    t1 = Trigger(late_m=0.5)
    assert drive(t1, tbl, [3.0, 3.5, 3.9, 5.3]) == ["00CC"]
    t2 = Trigger(late_m=0.5)
    assert drive(t2, tbl, [3.0, 3.5, 3.9, 6.5]) == [] and t2.misses[-1][0] == "00CC"


def test_lead_fires_early():
    tbl, trig = taught(), Trigger(lead_m=0.2)
    xs = [i * 0.05 for i in range(200)]
    fired_at = None
    for x in xs:
        if trig.update(tbl, x, 0.0, 0.0):
            fired_at = x
            break
    assert fired_at == pytest.approx(4.8, abs=0.051)


def test_json_roundtrip():
    tbl = taught()
    tbl.map_name = "kim2a_route"
    back = TagTable.from_json(tbl.to_json())
    tw = back.find("00CC", 0.0)
    assert back.map_name == "kim2a_route" and tw.passes == 3 and tw.x == pytest.approx(5.0)
    with pytest.raises(ValueError):
        TagTable.from_json({"version": 2})


@pytest.mark.parametrize("mode,rfid,mapped", [
    ("off", True, False), ("shadow", True, False)])
def test_arbiter_rfid_modes(mode, rfid, mapped):
    a = Arbiter(mode)
    assert a.decide("rfid", "00CC", 0.0, True)[0] is rfid
    assert a.decide("map", "00CC", 0.1, True)[0] is mapped


def test_arbiter_backup_first_wins():
    a = Arbiter("backup", dedupe_s=3.0)
    assert a.decide("map", "00CC", 10.0, True)[0]
    act, why = a.decide("rfid", "00CC", 10.4, True)
    assert not act and "duplicate" in why
    assert a.decide("rfid", "00CC", 20.0, True)[0]          # next pass


def test_arbiter_live():
    a = Arbiter("live")
    assert a.decide("map", "00CC", 1.0, True)[0]
    assert not a.decide("rfid", "00CC", 1.2, True)[0]       # twin ready: logged only
    assert a.decide("rfid", "00AA", 1.3, False)[0]          # no twin yet: the real tag acts
    with pytest.raises(ValueError):
        a.set_mode("auto")


def test_shadow_stats():
    s = ShadowStats()
    s.add("00CC", 0.012, 0.0, 1.0)
    s.add("00CC", -0.030, 0.01, 2.0)
    row = s.summary()[0]
    assert row["n"] == 2 and row["last_mm"] == -30 and row["max_abs_mm"] == 30 and s.worst_mm() == 30
