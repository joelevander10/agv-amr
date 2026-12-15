from conftest import engineer
import csv

from core.lidar_watch import LidarEventLog, LidarFilter, zone_from_di

# agv1 wiring: DI12 ready, DI13 outer, DI14 middle, DI15 inner, NC fields
RDY, OUT, MID, INN = 12, 13, 14, 15


def di(ready=True, outer=False, middle=False, inner=False, nc=True):
    bits = [False] * 16
    bits[RDY] = ready
    for idx, obj in ((OUT, outer), (MID, middle), (INN, inner)):
        bits[idx] = (not obj) if nc else obj
    return bits


def z(bits, nc=True):
    return zone_from_di(bits, nc, RDY, INN, MID, OUT)


def test_zone_from_di_nc_and_no():
    assert z(di()) is None
    assert z(di(outer=True)) == "outer"
    assert z(di(outer=True, middle=True)) == "middle"
    assert z(di(outer=True, middle=True, inner=True)) == "inner"
    assert z(di(ready=False)) == "fault"
    assert z(di(inner=True, nc=False), nc=False) == "inner"
    assert z(None) is None


def test_filter_off_passes_everything():
    f = LidarFilter(0)
    assert f.update("inner", 0.0) == "inner"
    assert f.update(None, 0.01) is None


def test_filter_drops_short_blip_and_passes_held_field():
    f = LidarFilter(0.06)
    t = 0.0
    assert f.update("inner", t) is None            # 1 sample
    assert f.update("inner", t + 0.03) is None     # 30 ms
    assert f.update(None, t + 0.04) is None        # gone: blip ignored
    t = 1.0
    for k in range(6):
        assert f.update("inner", t + k * 0.01) is None
    assert f.update("inner", t + 0.06) == "inner"  # held 60 ms -> brake
    assert f.update(None, t + 0.07) is None        # clearing is immediate


def test_filter_escalation_keeps_timer_and_dropout_restarts():
    f = LidarFilter(0.05)
    f.update("outer", 0.0)
    f.update("inner", 0.03)                        # object getting closer
    assert f.update("inner", 0.05) == "inner"      # timer started with outer
    f = LidarFilter(0.05)
    f.update("inner", 0.0)
    f.update(None, 0.02)                           # drop-out restarts
    assert f.update("inner", 0.03) is None
    assert f.update("inner", 0.07) is None
    assert f.update("inner", 0.08) == "inner"


def test_filter_middle_confirmed_then_inner_needs_own_hold():
    f = LidarFilter(0.05)
    f.update("middle", 0.0)
    assert f.update("middle", 0.05) == "middle"
    assert f.update("inner", 0.06) == "middle"
    assert f.update("inner", 0.11) == "inner"


def test_event_log_blip_object_and_csv(tmp_path):
    p = tmp_path / "lidar.csv"
    log = LidarEventLog(blip_ms=150, csv_path=str(p))
    ctx = {"mode": "running", "speed_mode": "SLOW", "speed": 0.3, "tag": "00CC", "ignored": False}
    # 30 ms inner blip
    assert log.sample("inner", 0.00, 1000.0, ctx) is None
    log.sample("inner", 0.03, 1000.03, ctx)
    ev = log.sample(None, 0.03, 1000.03, ctx)
    assert ev["blip"] and ev["worst"] == "inner" and ev["ms"] == 30 and ev["tag"] == "00CC"
    # real object outer > middle > inner > middle, 1 s
    for t, zz in ((1.0, "outer"), (1.2, "middle"), (1.4, "inner"), (1.8, "middle")):
        log.sample(zz, t, 1000 + t, ctx)
    assert log.open_event(1.9)["worst"] == "inner"
    ev = log.sample(None, 2.0, 1002.0, ctx)
    assert not ev["blip"] and ev["ms"] == 1000 and ev["seq"] == "outer>middle>inner>middle"
    assert log.counts == {"outer": 0, "middle": 0, "inner": 2, "fault": 0, "blips": 1}
    rows = list(csv.DictReader(open(p)))
    assert len(rows) == 2 and rows[1]["worst"] == "inner"
    log.clear()
    assert not log.events and log.counts["inner"] == 0


def test_di_reader_hook_and_api(monkeypatch):
    import asyncio
    import config
    import modes
    import app.app as web
    from drivers.modbus_di import DIReader
    from state import AMRState

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        st = AMRState()
        st.lidar_log = LidarEventLog(blip_ms=150)
        st.current_mode = "running"
        monkeypatch.setattr(config, "LIDAR_ENABLED", True)
        rd = DIReader()
        # filter on: one 10 ms inner sample is logged but the AGV does not react
        monkeypatch.setattr(config, "LIDAR_FILTER_MS", 60.0)
        rd._lidar_sample(st, di(inner=True))
        st.latest_di = di(inner=True)
        assert st.lidar_log.raw == "inner"
        assert modes._lidar_zone(st) is None
        rd._lidar_sample(st, di())
        assert len(st.lidar_log.events) == 1 and st.lidar_log.events[0]["blip"]
        # filter off: the old behaviour (raw DI)
        monkeypatch.setattr(config, "LIDAR_FILTER_MS", 0.0)
        st.latest_di = di(inner=True)
        assert modes._lidar_zone(st) == "inner"
        assert modes._lidar_zone(st, ignore_fields=True) is None
        monkeypatch.setattr(web, "_state", st)
        web.app.testing = True
        c = engineer(web.app.test_client())
        assert c.get("/io").status_code == 200
        d = c.get("/api/lidar").get_json()
        assert d["log"] and d["counts"]["blips"] == 1 and d["events"][0]["worst"] == "inner"
        assert c.post("/api/lidar/clear").get_json()["ok"]
        assert c.get("/api/lidar").get_json()["events"] == []
    finally:
        loop.close()


def test_lidar_switch_works_while_running_and_is_saved(tmp_path, monkeypatch):
    import asyncio
    import json
    import config
    import app.app as web
    from state import AMRState

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        f = tmp_path / "lidar_switch.json"
        monkeypatch.setattr(config, "LIDAR_SWITCH_FILE", str(f))
        monkeypatch.setattr(config, "LIDAR_ENABLED", True)
        st = AMRState()
        st.current_mode = "running"
        monkeypatch.setattr(web, "_state", st)
        web.app.testing = True
        c = engineer(web.app.test_client())
        r = c.post("/api/params/features", json={"LIDAR_ENABLED": False})
        assert r.status_code == 200 and r.get_json()["LIDAR_ENABLED"] is False
        assert config.LIDAR_ENABLED is False
        assert json.load(open(f))["LIDAR_ENABLED"] is False
        # other switches stay locked while running
        assert c.post("/api/params/features", json={"CAN_ENABLED": False}).status_code == 403
        assert c.get("/api/state").get_json()["agv"]["lidar_enabled"] is False
        assert c.post("/api/params/features", json={"LIDAR_ENABLED": True}).get_json()["LIDAR_ENABLED"] is True
        assert json.load(open(f))["LIDAR_ENABLED"] is True
    finally:
        loop.close()


def test_manual_lidar_forward_only(monkeypatch):
    import config
    from modes import _ManualLidar
    monkeypatch.setattr(config, "LIDAR_RESUME_DELAY_S", 2.0)
    monkeypatch.setattr(config, "LIDAR_OUTER_PERCENT", 60.0)
    monkeypatch.setattr(config, "LIDAR_MIDDLE_PERCENT", 30.0)
    m = _ManualLidar()
    # clear: everything passes at full speed
    assert m.step(None, "forward", 0.0, 100.0) == ("forward", 1.0, None)
    # outer / middle slow forward only
    assert m.step("outer", "forward", 0.1, 100.1)[:2] == ("forward", 0.6)
    assert m.step("middle", "fwd_left", 0.2, 100.2)[:2] == ("fwd_left", 0.3)
    assert m.step("middle", "reverse", 0.3, 100.3)[:2] == ("reverse", 1.0)
    # inner, nobody pressing forward: blocked silently (no pop-up)
    assert m.step("inner", "idle", 0.4, 100.4) == ("idle", 1.0, None)
    # forward asked -> braked, pop-up; reverse and turns still allowed
    ms, sc, stop = m.step("inner", "forward", 0.5, 100.5)
    assert ms == "idle" and stop["reason"] == "inner" and stop["manual"]
    assert m.step("inner", "reverse", 0.6, 100.6)[0] == "reverse"
    assert m.step("inner", "left", 0.7, 100.7)[0] == "left"
    # clear: countdown, still blocked, then forward again
    ms, sc, stop = m.step(None, "forward", 1.0, 101.0)
    assert ms == "idle" and stop["reason"] == "clear" and stop["resume_in"] == 2.0
    assert m.step(None, "forward", 2.9, 102.9)[0] == "idle"
    assert m.step(None, "forward", 3.0, 103.0) == ("forward", 1.0, None)
    # lidar not ready blocks forward too
    assert m.step("fault", "fwd_right", 4.0, 104.0)[2]["reason"] == "fault"


def test_lidar_in_manual_switch_saved(tmp_path, monkeypatch):
    import asyncio
    import json
    import config
    import app.app as web
    from state import AMRState

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        f = tmp_path / "sw.json"
        monkeypatch.setattr(config, "LIDAR_SWITCH_FILE", str(f))
        monkeypatch.setattr(config, "LIDAR_IN_MANUAL", True)
        st = AMRState()
        st.current_mode = "manual"
        monkeypatch.setattr(web, "_state", st)
        web.app.testing = True
        c = engineer(web.app.test_client())
        d = c.post("/api/params/features", json={"LIDAR_IN_MANUAL": False}).get_json()
        assert d["LIDAR_IN_MANUAL"] is False and config.LIDAR_IN_MANUAL is False
        saved = json.load(open(f))
        assert saved["LIDAR_IN_MANUAL"] is False and "LIDAR_ENABLED" in saved
    finally:
        loop.close()
