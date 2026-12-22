"""Goodyear jobs end to end (2026-12-22): missions/goodyear.json, the real station's orders and grants, the
real bridge decisions and the real FollowJob, on the proposal drawing (goodyear_world)."""
import math

import pytest
from agv_core import mission as missions
from fleet import dispatch as dsp
from fleet import goodyear as gy
from goodyear_world import AT, SITE, GoodyearWorld, Hub, graph, metres, polyline, start_up, zone_polygons

from amr_line import job as lj
from amr_line import order as om
from amr_line import tape_graph as tg
from amr_line import trip as tripmod
from amr_line import trip_route as trr
from amr_station import vda_order

GRAPH, ZONES = graph(), zone_polygons()


def compiled(line, zones=ZONES):
    trip = tripmod.Trip(SITE, SITE["MACHINES"][line], [line])
    return trip, trr.compile_trip(trip, SITE, GRAPH, release=zones)


def pair(tmp_path, serial="agv1"):
    hub = Hub(tmp_path, (serial,))
    w = GoodyearWorld(tmp_path / serial, serial, hub, GRAPH, ZONES)
    hub.worlds[serial] = w
    return hub, w


def run(hub, w, cond, seconds):
    """The AGV's ticks with the station's step every half second."""
    end = w.t + seconds
    while w.t < end:
        w.tick()
        if w.t - hub.now >= 0.5:
            hub.now = w.t
            hub.station.step(w.t)
        if cond():
            return True
    return False


def waiting(w, node):
    return w.job.order is not None and w.job.order.active and w.job.order.last_node_id == node \
        and w.job.state in ((lj.IDLE, lj.DONE) if node == "HOME" else (lj.HOLD,)) and "RUNNING" in \
        w.job.order.status.values()


def ready(tmp_path):
    hub, w = pair(tmp_path)
    start_up(w)
    assert w.not_ready() == [], w.not_ready()
    return hub, w


def called(tmp_path, line="VMI5"):
    hub, w = ready(tmp_path)
    assert hub.station.command("call", {"line": line}, w.t)[0]
    assert run(hub, w, lambda: waiting(w, "HOME"), 40.0), (w.job.reason, w.refusal(), w.not_ready())
    return hub, w


# -- the mission file against the drawing and the station ------------------------------------------------
def test_the_mission_serves_every_line_of_the_station_and_nothing_else():
    assert set(SITE["MACHINES"]) == set(gy.LINES)
    for line in gy.LINES:
        assert SITE["GROUPS"][SITE["MACHINES"][line]]["machines"][line] == {"swap": gy.dock_node(line)}
    assert (SITE["HOME"], SITE["DROP"]) == (gy.HOME_NODE, gy.PAINT_NODE)
    assert set(SITE["DOCK_ZONES"]) <= set(gy.vda_zones())


@pytest.mark.parametrize("line", list(gy.LINES))
def test_a_line_s_trip_stops_and_passes_zones_as_the_station_expects(line):
    trip, route = compiled(line)
    assert [s["id"] for s in route.stops] == ["HOME", gy.dock_node(line), "PAINT", "HOME"]
    assert [p["role"] for p in trip.plan] == ["machine", "drop", "home"]
    S0 = route.stops[0]["S"]
    # 1 m: the station counts the spur crossing with its up-lane length
    for stop, (p, _name) in zip(route.stops, gy.route(line).stops, strict=False):
        assert stop["S"] - S0 == pytest.approx(p, abs=1.1), (line, stop["id"])
    assert [z["zone"] for z in route.release_zones] == [c["zone"] for c in gy.crossings(line)]
    assert not any(z["home"] for z in route.release_zones)      # it comes home empty


def test_every_fork_order_is_the_side_the_drawing_shows():
    """Left and right of every junction, from the tapes' own geometry: at a diverge the other tape leaves on
    the far side of the order, at a merge it comes in on the far side of the side held."""
    out_of, into = {}, {}
    edges = [(e, [metres(p) for p in pts]) for e, pts in gy.POINTS.items()]
    near = lambda a, b: math.dist(a, b) < 0.01  # noqa: E731
    for name, px in AT.items():
        if name.startswith("X"):
            continue
        out_of[name] = [p for _e, p in edges if near(p[0], metres(px))]
        into[name] = [p for _e, p in edges if near(p[-1], metres(px))]
    out_of["J-SPUR"].append([metres(AT["J-SPUR"]), metres(AT["X-SPUR"])])
    into["J-UP"].append([metres(AT["X-UP"]), metres(AT["J-UP"])])
    seen = set()
    for cid, c in SITE["CIRCUITS"].items():
        line = next(m for m, g in SITE["MACHINES"].items() if SITE["GROUPS"][g]["circuit"] == cid)
        pts = [metres(p) for p in polyline(line)]
        for it in c["items"]:
            if it["kind"] != "junction" or it["id"].startswith("X"):
                continue
            here = metres(AT[it["id"]])
            k = next(k for k, p in enumerate(pts) if near(p, here))
            merge = it["order"] == "merge"
            tapes = into[it["id"]] if merge else out_of[it["id"]]
            assert len(tapes) == 2, it
            mine = pts[k - 1] if merge else pts[k + 1]
            far = [t for t in tapes if not near(t[-2] if merge else t[1], mine)]
            if len(far) != 1:                       # the drawn edges are cut differently: compare headings
                raise AssertionError((cid, it, tapes, mine))
            p = far[0][-2] if merge else far[0][1]
            # How far left of the way through the junction each tape lies: the way in at a diverge, the way
            # out at a merge.
            a, b = (here, pts[k + 1]) if merge else (pts[k - 1], here)
            fwd = math.atan2(b[1] - a[1], b[0] - a[0])
            lat = lambda q: (-(q[0] - here[0]) * math.sin(fwd) + (q[1] - here[1]) * math.cos(fwd)) \
                / math.dist(q, here)  # noqa: B023, E731
            want = it.get("steer") or it["order"]
            got = "left" if lat(mine) > lat(p) else "right"
            assert want == got, (cid, it, round(lat(mine), 2), round(lat(p), 2))
            seen.add(it["id"])
    assert seen == {j for j in SITE["JUNCTIONS"] if not j.startswith("X")}


def test_a_stop_in_a_zone_that_is_no_dock_zone_is_still_refused():
    trip = tripmod.Trip(SITE, "VMI1", ["VMI1"])
    with pytest.raises(ValueError, match="DOCK-VMI1 lies inside zone BR-V1"):
        trr.compile_trip(trip, {**SITE, "DOCK_ZONES": ("BR-PAINT",)}, GRAPH, release=ZONES)


# -- the order the station sends, through the vehicle's own check -----------------------------------------
@pytest.mark.parametrize("line", list(gy.LINES))
def test_the_station_s_order_is_the_vehicle_s_canonical_order(line):
    body = dsp.order("gvi", "agv1", line, gy.order_id(line, "20261222T000001"), 1, "t", 7)
    want = vda_order.canonical_order(SITE, line, body["orderId"])
    assert (body["nodes"], body["edges"]) == (want["nodes"], want["edges"])


def test_every_circuit_compiles_for_the_shadow_locator():
    """tape_runtime follows profile tape_loc.shadow_circuit between trips; make_profile sets C-SPUR."""
    for cid, c in SITE["CIRCUITS"].items():
        r = tg.compile_route(cid, c, GRAPH)
        assert r.stops[0]["id"] == r.stops[-1]["id"] == "HOME"


def _check(body, site=SITE, now=0.0):
    import json
    ring = vda_order.StateRing()
    ring.sent(7, 0.0)
    r = vda_order.check_order(json.dumps(body).encode(), False, manufacturer="gvi", serial="agv1", site=site,
                              state_order_id="", state_machine="", ring=ring, now=now)
    return r.outcome, r.error or r.machine, r.reason


def _body(line="F2.5", **over):
    return {**dsp.order("gvi", "agv1", line, "O-1", 1, "t", 7), **over}


def test_only_an_exact_fresh_goodyear_order_passes():
    assert _check(_body()) == ("accept", "F2.5", "")
    b = _body()
    b["nodes"][2]["nodeId"] = "PAINT2"
    assert _check(b) == ("refuse", "VALIDATION_FAILURE", "SHAPE")
    b = _body()
    b["nodes"][1]["actions"][0]["actionType"] = "dropLorry"
    assert _check(b) == ("refuse", "INVALID_ORDER_ACTION", "ACTION")
    b = _body()
    b["nodes"][1]["actions"][0]["actionParameters"][0]["value"] = "VMI1"  # another dock
    assert _check(b) == ("refuse", "INVALID_ORDER_ACTION", "ACTION")
    b = _body()
    del b["nodes"][2], b["edges"][1]                                            # no paint drop
    assert _check(b)[2] == "SHAPE"
    assert _check(_body(), now=6.0) == ("refuse", "STALE_ORDER", "SEEN_STATE_HEADER")
    b = _body()
    del b["seenStateHeaderId"]
    assert _check(b)[2] == "MISSING_seenStateHeaderId"


def test_the_two_sites_never_take_each_other_s_orders():
    old = missions.load_site("site-103-shared-agv1")
    assert _check(_body("VMI1"), old)[2] == "SHAPE"
    theirs = {**_body(), **vda_order.canonical_order(old, "MRU1", "O-1")}
    assert _check(theirs)[2] == "SHAPE"
    assert _check(theirs, old)[0] == "accept"


# -- whole jobs, the real station in the loop ----------------------------------------------------------------
@pytest.mark.parametrize("line", list(gy.LINES))
def test_a_whole_job(tmp_path, line):
    hub, w = called(tmp_path, line)
    job, st = w.job, hub.station
    assert st.disp.jobs["agv1"]["line"] == line
    assert run(hub, w, lambda: False, 20.0) is False and job.state in (lj.IDLE, lj.DONE)   # it waits
    assert w.S == pytest.approx(w.route.S_start, abs=0.01), "nothing moves before START"
    held = []
    for node, seq in ((gy.HOME_NODE, 0), (gy.dock_node(line), 2), (gy.PAINT_NODE, 4)):
        assert run(hub, w, lambda n=node: waiting(w, n), 900.0), (node, job.reason, w.S)
        assert run(hub, w, lambda: False, 1.5) is False
        body = w.bodies[-1]
        view = job.serve_status()                           # what the operator's page is told
        assert (view["serve_work"], view["serve_stopped"], view["trip_machines"]) == \
            ({0: "hook", 2: "swap", 4: "drop"}[seq], True, line)
        assert (body["lastNodeId"], body["lastNodeSequenceId"], body["driving"]) == (node, seq, False)
        assert [a["actionStatus"] for a in body["actionStates"]] == \
            ["FINISHED"] * (seq // 2) + ["RUNNING"] + ["WAITING"] * (2 - seq // 2)
        assert not [e for e in body["errors"] if e["errorType"] != "AGV_HOLD"], body["errors"]
        held.append([r["zoneId"] for r in body["zoneRequests"] if r["requestStatus"] == "GRANTED"])
        w.press_start()
    assert run(hub, w, lambda: job.state == lj.DONE, 600.0), (job.reason, w.S)
    assert "MISSED" not in job.result
    assert {r["verdict"] for r in job.tape.fork_log} <= {"ordered", "unjudged"}
    assert w.S == pytest.approx(w.route.S_end, abs=0.1)
    assert run(hub, w, lambda: st.disp.home_queue == ["agv1"], 3.0)
    assert [d[0] for d in st.disp.done] == [line] and st.disp.calls == []
    assert job.zones.entries == {}, "every zone given back, none waits for a person at HOME"
    # The dock's pull-in is held while the AGV stands in it, PAINT's too.
    if gy.DOCKS[line][0] in gy.BRANCHES:
        assert "BR-" + gy.DOCKS[line][0][3:].upper() in held[1]
    assert "BR-PAINT" in held[2]
    # Empty at HOME: ready for the next order once SETTLING is over, with no confirmation press.
    assert run(hub, w, lambda: w.not_ready() == [], 10.0), w.not_ready()


def test_two_jobs_in_a_row_need_nothing_in_between(tmp_path):
    hub, w = called(tmp_path, "B3")
    hub.station.command("call", {"line": "B2"}, w.t)
    for k, line in enumerate(("B3", "B2")):
        for node in ("HOME", gy.dock_node(line), "PAINT"):
            assert run(hub, w, lambda n=node: waiting(w, n), 900.0), (line, node, w.job.reason, w.refusal())
            w.press_start()
        assert run(hub, w, lambda n=k: len(hub.station.disp.done) == n + 1, 600.0), w.job.reason
    assert [d[0] for d in hub.station.disp.done] == ["B3", "B2"]


# -- HOME: nothing moves by itself, and the order survives what an operator does there -----------------------
def test_the_order_at_home_waits_and_a_stopped_warning_waits_again(tmp_path):
    hub, w = called(tmp_path)
    assert not w.job.wants_power()                          # no torque while a person hooks
    assert "hook an empty trolley" in w.job.reason and "VMI5" in w.job.reason
    w.press_start()
    w.tick()
    assert w.job.state == lj.ARMED
    w.tick(field_clear=False)                               # somebody steps in front
    assert w.job.state in (lj.IDLE, lj.DONE) and waiting(w, "HOME")
    assert run(hub, w, lambda: w.job.state == lj.RUNNING, 10.0) is False, "it must not go on by itself"
    w.press_start()
    w.tick()
    w.tick(reset_edge=True)                                 # Reset: the same
    assert waiting(w, "HOME")
    w.press_start()
    assert run(hub, w, lambda: w.job.state == lj.RUNNING, 10.0), w.job.reason
    assert w.job.order.status == {"att": om.FINISHED, "mw": om.WAITING, "mw2": om.WAITING}


def test_leaving_auto_in_the_warning_goes_back_to_waiting(tmp_path):
    hub, w = called(tmp_path)
    w.press_start()
    w.tick()
    w.tick(panel_auto=False)
    assert waiting(w, "HOME") and w.job.state != lj.FAULT, w.job.reason
    w.tick(panel_auto=False, start_edge=True)
    w.tick()
    assert waiting(w, "HOME")                               # START in MANUAL does nothing


def test_a_second_order_is_refused_while_one_waits_at_home(tmp_path):
    hub, w = called(tmp_path)
    w.job.order_request("OTHER-1", "VMI1")
    w.tick()
    assert w.refusal()[0] == om.OTHER_ORDER_ACTIVE and w.job.order.machine == "VMI5"


def test_pushed_off_home_the_order_ends_and_the_call_goes_back(tmp_path):
    hub, w = called(tmp_path)
    w.counts = (w.counts[0] + 4000000, w.counts[1] - 4000000)
    w.tick()
    w.tick()
    assert not w.job.order.active and w.job.trip is None
    assert w.job.order.cancelled_reason == om.NOT_AT_HOME
    assert run(hub, w, lambda: [c["line"] for c in hub.station.disp.calls] == ["VMI5"], 3.0)
    assert hub.station.disp.done == [], "a job that never left is not a finished job"


def test_the_station_can_take_the_order_back_at_home(tmp_path):
    hub, w = called(tmp_path)
    w.job.order_cancel(w.job.order.order_id, "C1")
    w.tick()
    assert w.job.order_snapshot()["cancel_status"] == "FINISHED" and not w.job.order.active
    assert w.job.trip is None
    w.press_start()
    w.drive(3.0)
    assert w.job.state != lj.RUNNING


def test_the_job_cannot_be_changed_under_a_waiting_order(tmp_path):
    hub, w = called(tmp_path)
    assert w.job.set_mission(None)[0] is False and waiting(w, "HOME")


def test_home_without_the_paint_drop_asks_for_the_trolley(tmp_path):
    """PAINT passed without its START (I am at, past it): a full lorry may still be on."""
    hub, w = called(tmp_path, "B2")
    for node in ("HOME", "DOCK-B2", "PAINT"):
        assert run(hub, w, lambda n=node: waiting(w, n), 900.0), w.job.reason
        w.press_start()
    assert run(hub, w, lambda: w.job.state == lj.RUNNING, 10.0)
    w.job.trip.served.discard("PAINT")
    assert run(hub, w, lambda: w.job.state == lj.DONE, 600.0), w.job.reason
    assert "MISSED trolley drop at PAINT" in w.job.result
    run(hub, w, lambda: False, 6.0)
    assert w.not_ready() == [om.TROLLEY_NOT_CONFIRMED]
    assert hub.station.command("call", {"line": "B2"}, w.t)[0]
    assert run(hub, w, lambda: w.job.trip is not None, 10.0) is False, "no order while it says so"
    assert hub.station.disp.home_queue == ["agv1"], "it is not thrown out of the queue for that"
    w.press_start()                                         # trolley off: only a confirmation
    assert run(hub, w, lambda: waiting(w, "HOME"), 20.0), (w.job.reason, w.not_ready())


def test_a_first_drive_without_the_station(tmp_path):
    """station.enabled false: a call on Run -> Calls, START at HOME, the same stops."""

    class Local(GoodyearWorld):
        JOB_ARGS = {}

        def bridge(self):
            pass

    w = Local(tmp_path, g=GRAPH, zones=ZONES)
    assert w.job.confirm_off()[0] and w.job.trip_call("B3", w.t)[0]
    w.press_start()
    assert w.until(lambda: w.job.state == lj.RUNNING, 10.0), w.job.reason
    for stop in ("DOCK-B3", "PAINT"):
        assert w.until(lambda: w.job.state == lj.HOLD, 900.0), w.job.reason
        assert w.job.hold_cause == "station" and w.job.tape.stop["tag"] == stop
        w.press_start()
    assert w.until(lambda: w.job.state == lj.DONE, 600.0), w.job.reason
    assert w.job.result == "SPUR trip B3: served"


# -- three AGVs: the grants keep the real vehicles out of each other's zones -----------------------
def test_three_agvs_never_share_a_zone(tmp_path):
    names = ("agv1", "agv2", "agv3")
    hub = Hub(tmp_path, names)
    for n in names:
        hub.worlds[n] = GoodyearWorld(tmp_path / n, n, hub, GRAPH, ZONES)
        start_up(hub.worlds[n])
    ws = list(hub.worlds.values())
    for line in ("VMI1", "B2", "VMI5", "F2.5", "VMI1", "B1"):
        hub.station.command("call", {"line": line}, ws[0].t)
    inside, waits = 0, 0
    t0 = ws[0].t
    while len(hub.station.disp.done) < 5 and ws[0].t - t0 < 4000:
        for w in ws:
            if any(waiting(w, x) for x in ("HOME", "PAINT", *map(gy.dock_node, gy.LINES))):
                w.idle = getattr(w, "idle", 0) + 1
                if w.idle > 400:                            # an operator, some seconds later
                    w.idle = 0
                    w.press_start()
            w.tick()
        if ws[0].t - hub.now >= 0.5:
            hub.now = ws[0].t
            hub.station.step(ws[0].t)
            use = {}
            for w in ws:
                waits += w.job.hold_cause == "traffic"
                if w.job.trip is None or not w.job.order.departed:
                    continue
                for z in w.route.release_zones:
                    if z["S_in"] + 0.02 < w.S < z["S_out"] - 0.02:
                        use.setdefault(z["zone"], []).append(w.serial)
            inside += len(use)
            assert all(len(v) == 1 for v in use.values()), (ws[0].t, use)
    assert len(hub.station.disp.done) >= 5, [(w.serial, w.job.reason) for w in ws]
    assert inside and waits, "the AGVs must meet for this to mean anything"
