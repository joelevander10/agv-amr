"""Fleet traffic manager (tools/fleet_traffic.py) against the real AGV client
(core/vda5050.py, no MQTT): two AGVs, one merge, never both in the zone."""
import os
import sys

import pytest

import rfid_processor
from core import vda5050 as vda
from state import AMRState

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
from fleet_traffic import TrafficManager, build_route, is_wait, zone_of  # noqa: E402


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def make_agv():
    st = AMRState()
    st.current_mode = "armed"
    return vda.Vda5050Agv(st)


def read(agv, t):
    st = agv.state
    st.latest_rfid_tag = t
    rfid_processor._vda_hold_check(st, t)
    st.rfid_tag_count += 1
    agv._follow_agv()
    agv._traffic()


def physical(agv):
    """Next tag the AGV drives over (only if it may drive)."""
    if agv.state.vda_wait_release or agv.state.current_mode != "running":
        return None
    tags = [n["nodeId"] for n in agv.nodes if len(n["nodeId"]) == 4]
    return tags[0] if tags else None


def test_routes():
    assert build_route(None, [1]) == ["0000", "01E1", "00F1", "0000"]
    assert build_route("point_1", [1]) == ["0000", "00E1", "00F1", "0000"]
    assert build_route("point_3", [1, 3]) == ["0000", "01E1", "00F1", "00E3", "00F3", "0000"]
    assert build_route("point_2", [1]) == ["0000", "point_2", "01E1", "00F1", "0000"]
    assert build_route(None, [10]) == ["0000", "01EA", "00FA", "0000"]
    assert zone_of("01EA") == 10 and is_wait("00E3") and not is_wait("00F3")


def run(rule, ask_first, first_in_expected, priority=None, together=False):
    clk = Clock()
    tm = TrafficManager(rule=rule, clock=clk)
    tm.priority.update(priority or {})
    agvs = {"A-main": make_agv(), "B-branch": make_agv()}
    routes = {"A-main": build_route(None, [1]), "B-branch": build_route("point_1", [1])}
    order = [ask_first] + [k for k in agvs if k != ask_first]
    for k in order:                                     # same ask time: first order first
        agvs[k].on_order(tm.new_order(k, "o-" + k, routes[k]))
        assert agvs[k].order_active
    assert agvs["B-branch"].target == "point_1" and agvs["A-main"].target is None

    in_zone, entered, waited = set(), [], set()
    for k in order:                                     # START: ask_first asks first ...
        agvs[k].state.current_mode = "running"
        agvs[k]._traffic()
        if not together:
            clk.t += 0.1
        if not together:                                # ... and alone: free zone = its zone
            for key, body in tm.tick({kk: aa.state_body() for kk, aa in agvs.items()}):
                agvs[key].on_order(body)
    if together:                                        # both ask in the same fleet cycle
        clk.t = 0.0
        for key, body in tm.tick({kk: aa.state_body() for kk, aa in agvs.items()}):
            agvs[key].on_order(body)
    for step in range(40):
        clk.t += 1.0
        for k, a in agvs.items():
            t = physical(a)
            if t is None:
                if a.state.vda_wait_release:
                    waited.add(k)
                continue
            read(a, t)
            if t == "0000" and not a.nodes:
                a.state.last_run_end, a.state.current_mode = "homepost", "armed"
                a._follow_agv()
        for key, body in tm.tick({kk: aa.state_body() for kk, aa in agvs.items()}):
            agvs[key].on_order(body)
            assert not agvs[key].errors, agvs[key].errors
        # in the zone = at / past its wait tag and allowed to drive, until 00F1
        for k, a in agvs.items():
            inside = a.last_node_id in ("01E1", "00E1") and not a.state.vda_wait_release
            if inside and k not in in_zone:
                entered.append(k)
                in_zone.add(k)
            if not inside:
                in_zone.discard(k)
        assert len(in_zone) <= 1, f"both AGVs in the zone at step {step}"
    assert entered[:2] == [first_in_expected, [k for k in agvs if k != first_in_expected][0]]
    assert all(not a.order_active for a in agvs.values()), "both trips finished"
    assert tm.holder == {} and tm.requests == {}
    return waited


@pytest.mark.parametrize("rule,ask_first,first_in,together", [
    ("fifo", "B-branch", "B-branch", False), ("fifo", "A-main", "A-main", False),
    ("main", "B-branch", "B-branch", False),          # zone free when B asked: B gets it
    ("fifo", "B-branch", "B-branch", True), ("fifo", "A-main", "A-main", True),
    ("main", "B-branch", "A-main", True), ("branch", "A-main", "B-branch", True)])
def test_one_agv_per_zone(rule, ask_first, first_in, together):
    waited = run(rule, ask_first, first_in, together=together)
    assert waited == {[k for k in ("A-main", "B-branch") if k != first_in][0]}


def test_agv_priority_number():
    run("agv", "A-main", "B-branch", priority={"B-branch": 5}, together=True)


def test_traffic_off_releases_everything():
    tm = TrafficManager(enabled=False)
    body = tm.new_order("A", "o1", build_route(None, [1]))
    assert all(n["released"] for n in body["nodes"])


def test_armed_agv_does_not_lock_a_zone():
    clk = Clock()
    tm = TrafficManager(clock=clk)
    a = make_agv()
    a.on_order(tm.new_order("A", "o1", build_route(None, [1])))
    assert tm.tick({"A": a.state_body()}) == [] and tm.requests == {}    # waiting for START
    a.state.current_mode = "running"
    out = tm.tick({"A": a.state_body()})
    assert len(out) == 1 and tm.holder == {1: "A"}


def test_default_rule_is_main_line_first():
    assert TrafficManager().rule == "main"
    # branch AGV asked first, but both are asking at the decision: main line goes
    waited = run(TrafficManager().rule, "B-branch", "A-main", together=True)
    assert waited == {"B-branch"}
