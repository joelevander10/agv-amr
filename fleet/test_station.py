"""Checks for the main station: zone arbitration with main-line priority, the call queue, the Goodyear
zones, and three AGVs end to end on VDA 5050 zone requests.

    python3 -m fleet.test_station      # no pytest needed
    python3 -m pytest fleet/test_station.py
"""

from __future__ import annotations

from fleet import dispatch as dsp
from fleet import goodyear as gy
from fleet.zone_authority import GRANTED, QUEUED, REJECTED, REVOKED, ZoneAuthority

ZS = "TEST-1"


def st(header, *reqs, order="", node="HOME"):
    return {
        "headerId": header,
        "orderId": order,
        "lastNodeId": node,
        "nodeStates": [],
        "driving": False,
        "zoneRequests": [
            {"requestId": r, "zoneId": r.split(":")[1], "zoneSetId": ZS, "requestStatus": s} for r, s in reqs
        ],
    }


def authority(approach=None, zones=("M1", "M2")):
    za = ZoneAuthority(ZS, {z: "merge" for z in zones}, ["a", "b", "c"], approach, now=0.0)
    za.tick(10.0)  # past the start-up wait
    return za


def grants(out):
    return {(agv, rid): g for agv, rid, g in out}


def test_a_free_zone_is_granted_and_resent_until_heard():
    za = authority()
    out = grants(za.on_state("a", st(1, ("o1:M1:1", "REQUESTED")), 11.0))
    assert out == {("a", "o1:M1:1"): GRANTED}
    assert not za.on_state("a", st(2, ("o1:M1:1", "REQUESTED")), 11.5), "at most once a second"
    assert grants(za.on_state("a", st(3, ("o1:M1:1", "REQUESTED")), 12.1)) == {("a", "o1:M1:1"): GRANTED}
    assert not za.on_state("a", st(4, ("o1:M1:1", "GRANTED")), 13.0), "listed GRANTED: nothing to send"


def test_main_line_goes_before_an_older_branch_request():
    side = {"a": "branch", "b": "main", "c": "main"}
    za = authority(lambda agv, zone, state: side[agv])
    za.on_state("c", st(1, ("oc:M1:1", "REQUESTED")), 11.0)  # c takes M1
    za.on_state("c", st(2, ("oc:M1:1", "GRANTED")), 11.2)
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 12.0)  # a waits first (branch)
    out = grants(za.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 15.0))  # b later (main line)
    assert out[("b", "ob:M1:1")] == QUEUED and out[("a", "oa:M1:1")] == QUEUED
    for agv, h in (("a", 2), ("b", 2)):
        za.on_state(agv, st(h, (f"o{agv}:M1:1", "REQUESTED")), 15.5)
    out = grants(za.on_state("c", st(3), 16.0))  # c releases M1
    assert out.get(("b", "ob:M1:1")) == GRANTED and out.get(("a", "oa:M1:1")) != GRANTED
    assert za.holders["M1"]["agv"] == "b"


def test_equal_lines_go_first_come_first_served():
    za = authority()
    za.on_state("c", st(1, ("oc:M1:1", "REQUESTED")), 11.0)
    za.on_state("c", st(2, ("oc:M1:1", "GRANTED")), 11.1)
    za.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 12.0)
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 13.0)
    za.on_state("a", st(2, ("oa:M1:1", "REQUESTED")), 13.5)
    za.on_state("b", st(2, ("ob:M1:1", "REQUESTED")), 13.5)
    za.on_state("c", st(3), 14.0)
    assert za.holders["M1"]["agv"] == "b"


def test_a_briefly_quiet_agv_keeps_its_turn_and_loses_it_after_the_link_gap():
    """The AGV behind must not take the zone the one ahead waits for during a short Wi-Fi drop
    (it would then hold it while stuck behind that AGV); after LINK_GAP_S the quiet one is passed over."""
    za = authority()
    za.on_state("c", st(1, ("oc:M1:1", "REQUESTED")), 11.0)
    za.on_state("c", st(2, ("oc:M1:1", "GRANTED")), 11.1)
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 12.0)  # then a goes quiet
    za.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 20.0)
    za.on_state("c", st(3), 20.5)
    assert "M1" not in za.holders, "a asked first and was quiet for only 8.5 s"
    za.on_state("a", st(2, ("oa:M1:1", "REQUESTED")), 25.0)  # a is back
    assert za.holders["M1"]["agv"] == "a"
    # the same, but a never comes back: after LINK_GAP_S b gets it
    za = authority()
    za.on_state("c", st(1, ("oc:M1:1", "REQUESTED")), 11.0)
    za.on_state("c", st(2, ("oc:M1:1", "GRANTED")), 11.1)
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 12.0)
    za.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 20.0)
    za.on_state("c", st(3), 20.5)
    za.on_state("b", st(2, ("ob:M1:1", "REQUESTED")), 60.0)
    assert "M1" not in za.holders
    za.on_state("b", st(3, ("ob:M1:1", "REQUESTED")), 72.5)  # a quiet for 60.5 s
    assert za.holders["M1"]["agv"] == "b"


def test_a_broken_link_leaves_the_release_unconfirmed():
    za = authority()
    za.on_state("a", st(5, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("a", st(6, ("oa:M1:1", "GRANTED")), 11.5)
    za.on_state("a", st(0), 12.0)  # headerId went back: a restart
    assert za.holders["M1"]["unconfirmed"], "dropped after a restart: an operator must clear"
    za.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 12.5)
    assert za.holders["M1"]["agv"] == "a"
    ok, _ = za.operator_clear("M1", 13.0)
    assert ok
    za.tick(13.1)
    assert za.holders["M1"]["agv"] == "b"


def test_station_reconnect_and_long_gap_break_the_link():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("a", st(2, ("oa:M1:1", "GRANTED")), 11.5)
    za.station_reconnected()
    za.on_state("a", st(3), 12.0)
    assert "M1" in za.holders and za.holders["M1"]["unconfirmed"]
    zb = authority()
    zb.on_state("a", st(1, ("oa:M2:1", "REQUESTED")), 11.0)
    zb.on_state("a", st(2, ("oa:M2:1", "GRANTED")), 11.5)
    zb.on_state("a", st(3), 80.0)  # 68 s gap
    assert zb.holders["M2"]["unconfirmed"]


def test_unknown_zone_or_zone_set_is_rejected():
    za = authority()
    bad = st(1, ("oa:M9:1", "REQUESTED"))
    assert grants(za.on_state("a", bad, 11.0)) == {("a", "oa:M9:1"): REJECTED}
    other = st(2, ("oa:M1:1", "REQUESTED"))
    other["zoneRequests"][0]["zoneSetId"] = "SITE103-TRAFFIC-1"
    assert grants(za.on_state("a", other, 12.0)) == {("a", "oa:M1:1"): REJECTED}


def test_revoke_an_online_holder_then_free_when_it_drops():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("a", st(2, ("oa:M1:1", "GRANTED")), 11.5)
    ok, _ = za.operator_revoke("M1", 12.0)
    assert ok
    assert grants(za.on_state("a", st(3, ("oa:M1:1", "GRANTED")), 12.5)) == {("a", "oa:M1:1"): REVOKED}
    za.on_state("a", st(4), 13.0)
    assert "M1" not in za.holders


def test_an_offline_holder_is_revoked_only_after_60_s():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("a", st(2, ("oa:M1:1", "GRANTED")), 11.5)
    ok, text = za.operator_revoke("M1", 40.0)
    assert not ok and "60" in text
    ok, _ = za.operator_revoke("M1", 75.0)
    assert ok and "M1" not in za.holders


def test_two_holders_after_a_restart_freeze_everything():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "GRANTED")), 11.0)
    za.on_state("b", st(1, ("ob:M1:1", "GRANTED")), 11.2)
    assert za.critical
    assert not za.on_state("c", st(1, ("oc:M2:1", "REQUESTED")), 12.0), "nothing sent while critical"
    za.operator_resolve(13.0)
    assert za.on_state("c", st(2, ("oc:M2:1", "REQUESTED")), 14.0)


def test_the_holder_file_survives_a_station_restart():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("a", st(2, ("oa:M1:1", "GRANTED")), 11.5)
    zb = ZoneAuthority.from_dict(za.to_dict(), {"M1": "merge", "M2": "merge"}, ["a", "b", "c"], now=100.0)
    zb.on_state("b", st(1, ("ob:M1:1", "REQUESTED")), 100.5)
    zb.tick(104.0)
    assert zb.holders["M1"]["agv"] == "a", "held across the restart"
    zb.on_state("a", st(3, ("oa:M1:1", "GRANTED")), 104.5)  # a lists it: link good again
    zb.on_state("a", st(4), 105.0)
    zb.on_state("b", st(2, ("ob:M1:1", "REQUESTED")), 105.2)
    assert zb.holders["M1"]["agv"] == "b"


def test_a_wait_for_cycle_is_reported():
    za = authority()
    za.on_state("a", st(1, ("oa:M1:1", "REQUESTED")), 11.0)
    za.on_state("b", st(1, ("ob:M2:1", "REQUESTED")), 11.0)
    za.on_state("a", st(2, ("oa:M1:1", "GRANTED"), ("oa:M2:2", "REQUESTED")), 11.5)
    za.on_state("b", st(2, ("ob:M2:1", "GRANTED"), ("ob:M1:2", "REQUESTED")), 11.5)
    assert set(za.deadlock()) == {"a", "b"}


# ---------------------------------------------------------------------------------- dispatch
def free(header=1, **kw):
    s = {
        "headerId": header,
        "orderId": "",
        "lastNodeId": "HOME",
        "nodeStates": [],
        "driving": False,
        "operatingMode": "AUTOMATIC",
        "errors": [],
    }
    s.update(kw)
    return s


def test_calls_go_first_come_first_served_to_the_front_agv():
    ids = iter(range(100))
    d = dsp.Dispatcher(gy.LINES, ["a1", "a2", "a3"], lambda line: f"{line}-{next(ids)}")
    assert d.call("B1", 1.0)[0] and d.call("VMI2", 2.0)[0]
    assert not d.call("B1", 3.0)[0], "a line calls once"
    states = {a: (free(), 10.0) for a in ("a1", "a2", "a3")}
    out = d.tick(states, 10.0)
    assert out == [("a1", "B1", "B1-0")], "one AGV leaves at a time"
    assert d.tick(states, 11.0) == [], "a2 waits until a1 has driven off"
    states["a1"] = (free(orderId="B1-0", nodeStates=[{"nodeId": "DOCK-B1"}], driving=True), 12.0)
    d.tick(states, 12.0)
    states["a2"] = (free(header=2), 18.0)
    assert d.tick(states, 18.0) == [("a2", "VMI2", "VMI2-1")]


def test_a_faulted_front_agv_blocks_the_queue_until_moved():
    d = dsp.Dispatcher(gy.LINES, ["a1", "a2"], lambda line: line)
    d.call("B2", 1.0)
    states = {"a1": (free(errors=[{"errorLevel": "FATAL"}]), 5.0), "a2": (free(), 5.0)}
    assert d.tick(states, 5.0) == []
    assert d.set_home_order(["a2", "a1"])[0]
    assert d.tick(states, 5.5) == [("a2", "B2", "B2")]


def test_a_job_finishes_at_home_and_joins_the_back():
    d = dsp.Dispatcher(gy.LINES, ["a1", "a2"], lambda line: "o1")
    d.call("F2.5", 0.0)
    d.tick({"a1": (free(), 1.0), "a2": (free(), 1.0)}, 1.0)
    busy = free(orderId="o1", lastNodeId="DOCK-F2_5", nodeStates=[{"nodeId": "PAINT"}], driving=True)
    d.tick({"a1": (busy, 50.0), "a2": (free(), 50.0)}, 50.0)
    home = free(orderId="o1", lastNodeId="HOME")
    d.tick({"a1": (home, 600.0), "a2": (free(), 600.0)}, 600.0)
    assert d.home_queue == ["a2", "a1"] and d.done[0][0] == "F2.5"


def test_an_order_never_taken_up_puts_the_call_back():
    d = dsp.Dispatcher(gy.LINES, ["a1", "a2"], lambda line: "o1")
    d.call("VMI1", 0.0)
    d.tick({"a1": (free(), 1.0), "a2": (free(), 1.0)}, 1.0)
    out = d.tick({"a1": (free(), 20.0), "a2": (free(), 20.0)}, 20.0)
    assert out == [("a2", "VMI1", "o1")], "the call went back to the front and to the next AGV"
    assert "a1" not in d.home_queue, "a1 waits for an operator"


def test_the_order_body_is_vda5050_shaped():
    o = dsp.order("gvi", "agv1", "VMI3", "VMI3-1", 7, "2026-12-21T08:00:00.000Z")
    assert o["version"] == "3.0.0" and o["orderUpdateId"] == 0
    assert [n["nodeId"] for n in o["nodes"]] == ["HOME", "DOCK-VMI3", "PAINT", "HOME"]
    assert [n["sequenceId"] for n in o["nodes"]] == [0, 2, 4, 6] and [
        e["sequenceId"] for e in o["edges"]
    ] == [1, 3, 5]


# ---------------------------------------------------------------------------------- the site
def test_goodyear_zone_ids_fit_the_agv_request_id():
    import re

    ids = gy.vda_zones()
    assert all(re.fullmatch(r"[A-Za-z0-9_-]+", z) for z in ids)
    assert {"BR-PAINT", "XJ1", "M-UP_A"} <= set(ids)


def test_leaving_a_branch_is_the_branch_approach():
    c = {x["zone"]: x for x in gy.crossings("VMI1")}
    assert c["M-BOT_C"]["approach"] == "branch" and c["BR-V1"]["approach"] == "main"
    assert gy.approach("VMI1", 2, "M-BOT_C") == "branch"
    assert gy.approach("VMI2", 2, "M-BOT_C") == "main"
    assert gy.approach("VMI5", 2, "M-CORR_C") == "branch"


def test_three_agvs_on_zones_for_four_hours():
    from fleet.zone_sim import run

    r = run(v=0.7, hours=4.0, seed=2)
    assert not r["violations"], r["violations"][:3]
    assert not r["deadlocks"] and not r["stuck"]
    assert r["missed"] <= 2 and r["cycle_p95"] < 20


# ---------------------------------------------------------------------------------- the station node
class FakeLink:
    def __init__(self):
        self.sent = []

    def publish(self, topic, body):
        self.sent.append((topic, body))


def station(tmp, send_orders=False):
    from fleet.station import Station

    cfg = {
        "manufacturer": "gvi",
        "agvs": ["agv1", "agv2", "agv3"],
        "state_dir": tmp,
        "send_orders": send_orders,
    }
    link = FakeLink()
    return Station(
        cfg, link, 0.0, wall=lambda: "2026-12-21T08:00:00.000Z", stamp=lambda: "20261221T080000"
    ), link


def vda_state(header, *reqs, order="", node="HOME", nodes=(), driving=False):
    import json

    return json.dumps(
        {
            "headerId": header,
            "orderId": order,
            "lastNodeId": node,
            "nodeStates": [{"nodeId": n} for n in nodes],
            "driving": driving,
            "operatingMode": "AUTOMATIC",
            "errors": [],
            "zoneRequests": [
                {"requestId": r, "zoneId": r.split(":")[1], "zoneSetId": gy.ZONE_SET_ID, "requestStatus": s}
                for r, s in reqs
            ],
        }
    ).encode()


def test_the_station_answers_zone_requests_on_the_responses_topic():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        st, link = station(tmp)
        st.step(5.0)
        st.on_message(
            "vda5050/v3/gvi/agv1/state", vda_state(1, ("B2_1-x:XJ1:1", "REQUESTED"), order="B2_1-x"), 6.0
        )
        topic, body = link.sent[-1]
        assert topic == "vda5050/v3/gvi/agv1/responses" and body["version"] == "3.0.0"
        assert body["responses"] == [{"requestId": "B2_1-x:XJ1:1", "grantType": "GRANTED"}]
        st.on_message(
            "vda5050/v3/gvi/agv2/state", vda_state(1, ("B1-y:XJ1:1", "REQUESTED"), order="B1-y"), 6.5
        )
        assert link.sent[-1][1]["responses"] == [{"requestId": "B1-y:XJ1:1", "grantType": "QUEUED"}]
        st.on_message("vda5050/v3/other/agv2/state", vda_state(2), 7.0)  # another manufacturer: ignored
        st.on_message("vda5050/v3/gvi/agv9/state", vda_state(1), 7.0)  # not ours: ignored
        assert len(link.sent) == 2


def test_the_station_dispatches_but_sends_no_order_until_enabled():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        st, link = station(tmp)
        for a in ("agv1", "agv2", "agv3"):
            st.on_message(f"vda5050/v3/gvi/{a}/state", vda_state(1), 1.0)
        ok, _ = st.command("call", {"line": "VMI2"}, 1.5)
        st.step(5.0)
        assert ok and st.disp.jobs["agv1"]["line"] == "VMI2"
        assert not [t for t, _ in link.sent if t.endswith("/order")], "send_orders is false"
        st2, link2 = station(tmp + "/b", send_orders=True)
        for a in ("agv1", "agv2", "agv3"):
            st2.on_message(f"vda5050/v3/gvi/{a}/state", vda_state(1), 1.0)
        st2.command("call", {"line": "F2.5"}, 1.5)
        st2.step(5.0)
        ((topic, body),) = [(t, b) for t, b in link2.sent if t.endswith("/order")]
        assert topic == "vda5050/v3/gvi/agv1/order" and body["orderId"] == "F2_5-20261221T080000"
        assert gy.line_of_order(body["orderId"]) == "F2.5"


def test_operator_clear_needs_the_floor_check_and_the_station_survives_a_restart():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        st, _ = station(tmp)
        st.step(5.0)
        st.on_message("vda5050/v3/gvi/agv1/state", vda_state(1, ("o:M-UP_A:1", "REQUESTED")), 6.0)
        st.on_message("vda5050/v3/gvi/agv1/state", vda_state(2, ("o:M-UP_A:1", "GRANTED")), 6.5)
        st.command("call", {"line": "B4"}, 6.6)
        st.step(7.0)
        st2, _ = station(tmp)  # restart
        assert st2.za.holders["M-UP_A"]["agv"] == "agv1"
        assert st2.disp.jobs["agv1"]["line"] == "B4" and st2.disp.home_queue == ["agv2", "agv3"]
        st2.on_message("vda5050/v3/gvi/agv1/state", vda_state(0), 8.0)  # gone, link not confirmed
        assert st2.za.holders["M-UP_A"]["unconfirmed"]
        assert not st2.command("clear", {"zone": "M-UP_A"}, 9.0)[0]
        assert st2.command("clear", {"zone": "M-UP_A", "checked": "yes"}, 9.0)[0]
        assert "M-UP_A" not in st2.za.holders


def test_zones_are_granted_in_route_order_so_the_train_behind_cannot_lock_the_one_ahead():
    """Found by fleet/live_sim at 15 h: agv3 stood in XJ1 waiting for M-UP_A, which agv2 (behind it,
    waiting for XJ1) had already been granted."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        st, _ = station(tmp)
        st.step(5.0)
        st.on_message("vda5050/v3/gvi/agv3/state", vda_state(1, ("o3:XJ1:4", "REQUESTED")), 6.0)
        assert st.za.holders["XJ1"]["agv"] == "agv3"
        st.on_message("vda5050/v3/gvi/agv3/state", vda_state(2, ("o3:XJ1:4", "GRANTED")), 6.2)
        # agv2 comes up behind and asks for both, XJ1 first
        st.on_message(
            "vda5050/v3/gvi/agv2/state",
            vda_state(1, ("o2:XJ1:8", "REQUESTED"), ("o2:M-UP_A:9", "REQUESTED")),
            6.4,
        )
        assert "M-UP_A" not in st.za.holders  # not before it holds XJ1
        st.on_message(
            "vda5050/v3/gvi/agv3/state",
            vda_state(3, ("o3:XJ1:4", "GRANTED"), ("o3:M-UP_A:5", "REQUESTED")),
            6.6,
        )
        assert st.za.holders["M-UP_A"]["agv"] == "agv3" and not st.za.deadlock()
        # agv3 drives through and releases both: agv2 gets XJ1, then M-UP_A in the same pass
        st.on_message("vda5050/v3/gvi/agv3/state", vda_state(4), 30.0)
        st.on_message(
            "vda5050/v3/gvi/agv2/state",
            vda_state(2, ("o2:XJ1:8", "REQUESTED"), ("o2:M-UP_A:9", "REQUESTED")),
            30.2,
        )
        assert st.za.holders["XJ1"]["agv"] == "agv2" and st.za.holders["M-UP_A"]["agv"] == "agv2"


def test_the_web_page_renders():
    import tempfile

    from fleet.station import render

    with tempfile.TemporaryDirectory() as tmp:
        st, _ = station(tmp)
        st.on_message("vda5050/v3/gvi/agv1/state", vda_state(1, ("o:XJ1:1", "REQUESTED")), 6.0)
        st.step(6.0)
        page = render(st.status(6.5))
        assert "Goodyear main station" in page and "XJ1" in page and "call VMI1" in page


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        fn()
        print(f"ok  {name}")
    print(f"{len(tests)} tests passed")
