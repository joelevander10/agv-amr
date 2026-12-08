"""Localisation quality along the driven stretches (loc_quality, 2026-12-07)."""

import math

from amr_localization import loc_quality as lq


def qmap() -> lq.QualityMap:
    return lq.QualityMap(400, 200, 0.05, -10.0, -5.0)  # 20 m x 10 m


def drive(q, y, fit, x0=-9.0, x1=9.0, step=0.3):
    x = x0
    while x <= x1:
        q.add_scan((x, y, 0.0), fit(x))
        x += step


def test_a_good_aisle_is_good_and_has_no_spots():
    q = qmap()
    for _ in range(3):
        q._last = None
        drive(q, 0.0, lambda _x: 0.92)
    g = q.grades()
    assert (g == lq.GOOD).sum() > 10 and (g >= lq.WEAK).sum() == 0
    assert q.spots() == []


def test_a_poor_corner_is_bad_and_listed_first():
    q = qmap()
    for _ in range(3):
        q._last = None
        drive(q, 0.0, lambda x: 0.45 if 4.0 <= x <= 5.5 else 0.9)
    q.add_event((4.5, 0.0, 0.0), "lost")
    q.add_event((-6.0, 0.0, 0.0), "corrected")
    spots = q.spots()
    assert spots[0]["grade"] == "bad" and spots[0]["losses"] >= 1
    b = spots[0]["box"]
    assert b[0] <= 4.5 <= b[2] and b[1] <= 0.0 <= b[3]
    assert spots[0]["fit"] < 0.6 and "Tolerance" in spots[0]["advice"]
    assert any(s["grade"] == "weak" and s["corrections"] >= 1 for s in spots[1:])


def test_standing_still_counts_once():
    q = qmap()
    for _ in range(50):
        q.add_scan((0.0, 0.0, 0.0), 0.3)
    assert q.samples == 1
    assert q.add_scan((0.0, 0.0, math.radians(20)), 0.3)  # a turn on the spot counts again


def test_off_the_map_and_no_number_are_skipped():
    q = qmap()
    assert not q.add_scan((50.0, 0.0, 0.0), 0.9)
    assert not q.add_scan((0.0, 0.0, 0.0), float("nan"))
    assert not q.add_event(None, "lost") and not q.add_event((0.0, 0.0, 0.0), "other")


def test_fades_and_round_trips(tmp_path):
    q = qmap()
    drive(q, 0.0, lambda _x: 0.5)
    q.add_event((1.0, 0.0, 0.0), "lost")
    p = lq.path_for(str(tmp_path), "hall", 3)
    q.save(p)
    back = lq.load(p)
    assert back is not None and back.same_geometry(400, 200, 0.05, -10.0, -5.0)
    assert abs(float(back.loss.sum()) - 1.0) < 1e-3 and back.samples == q.samples
    back.fade(back.t_fade + lq.HALF_LIFE_S)
    assert abs(float(back.loss.sum()) - 0.5) < 1e-3
    assert lq.load(str(tmp_path / "missing.npz")) is None
