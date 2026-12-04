"""Checks for fleet/: the traffic rules on small hand-made routes, the VDA release, and the Goodyear site.

    python3 -m fleet.test_fleet        # no pytest needed (the vehicle image has none)
    python3 -m pytest fleet/test_fleet.py
"""

from __future__ import annotations

from fleet import goodyear as gy
from fleet.traffic import Route, Section, TrafficManager, Zone
from fleet.vda_release import apply_release, released_count


def line(prefix: str, n: int, length: float = 6.0, branch: bool = False) -> list[Section]:
    return [Section(f"{prefix}{k}", length, branch) for k in range(n)]


def test_a_route_refuses_a_section_twice():
    try:
        Route("bad", [Section("a", 1), Section("a", 1)])
    except ValueError as e:
        assert "twice" in str(e)
    else:
        raise AssertionError("duplicate section accepted")


def test_a_follower_stops_behind_the_leader_tail():
    r = Route("r", line("m", 10))
    tm = TrafficManager(lookahead=18)
    tm.add_agv("lead", r, 20.0, 5.3, 0)  # covers 14.7..20 -> m2, m3
    tm.add_agv("follow", r, 5.0, 5.3, 0)  # covers m0
    g = tm.step(0)
    assert g["follow"].until == 12.0  # m1 is free, m2 is the leader's
    assert g["follow"].waiting_on == "m2" and g["follow"].blocked_by == "lead"
    assert g["lead"].until == 42.0  # 20 + 18 = 38 falls in m6 (36..42): the whole section is locked


def test_the_tail_releases_a_section_only_when_it_is_past():
    r = Route("r", line("m", 5))
    tm = TrafficManager(lookahead=6, release_margin=0.3)
    tm.add_agv("a", r, 6.0, 5.3, 0)
    tm.step(0)
    tm.update("a", 11.5, 1)
    assert "m0" in tm.locks_of("a")  # tail at 6.2, m0 ends at 6.0, margin 0.3
    tm.update("a", 11.7, 2)
    assert "m0" not in tm.locks_of("a") and "m0" not in tm.owner


def test_a_stop_caps_the_lookahead_until_it_is_done():
    r = Route("r", line("m", 6), stops=[(9.0, "swap")])
    tm = TrafficManager(lookahead=30)
    tm.add_agv("a", r, 0.0, 1.6, 0)
    g = tm.step(0)
    assert g["a"].until == 9.0 and set(tm.locks_of("a")) == {"m0", "m1"}
    tm.update("a", 9.0, 1)
    assert tm.step(1)["a"].until == 9.0  # standing at the station: nothing new
    tm.stop_done("a", 2)
    assert tm.step(2)["a"].until == 36.0


def _merge_site():
    """Two feeders (a, b) into one merge section M, then a shared exit x0, x1."""
    a = line("a", 3)
    b = line("b", 3)
    out = [Section("M", 2.0)] + line("x", 3)
    return Route("A", a + out), Route("B", b + out), Zone("merge M", frozenset({"M"}), clear_after=True)


def test_a_merge_is_only_entered_when_the_train_can_get_out_of_it():
    ra, rb, z = _merge_site()
    tm = TrafficManager([z], lookahead=8)
    tm.add_agv("parked", ra, 23.9, 1.6, 0)  # on x0 (20..26), just past M
    tm.add_agv("b", rb, 16.0, 5.3, 0)  # 2 m short of M
    g = tm.step(0)
    assert g["b"].until == 18.0  # M is free, but the train would end up waiting inside it: x0 is taken
    assert (g["b"].waiting_on, g["b"].blocked_by) == ("x0", "parked")
    assert "M" not in tm.owner  # and nobody holds M while waiting for it


def test_the_main_line_goes_first_at_a_merge():
    main = line("m", 3)
    br = line("br", 2, 3.0, branch=True)
    out = [Section("M", 2.0)] + line("x", 3)
    r_main = Route("main", main + out)
    r_br = Route("branch", br + out)
    tm = TrafficManager([Zone("merge M", frozenset({"M"}))], lookahead=6)
    tm.add_agv("a_on_branch", r_br, 5.9, 1.6, 0)  # sorts first by name: the main line must win by rule
    tm.add_agv("z_main", r_main, 17.9, 1.6, 0)
    g = tm.step(0)
    assert "M" in tm.locks_of("z_main")
    assert g["a_on_branch"].blocked_by == "z_main" and "M" not in tm.locks_of("a_on_branch")


def test_a_docked_agv_on_a_branch_does_not_block_the_main_line():
    pre = line("p", 2)
    br = line("br", 3, 2.5, branch=True)
    post = [Section("J", 2.0)] + line("q", 3)
    mid = line("m", 2, 3.75)  # main line alongside the branch, same 7.5 m
    r_dock = Route("dock", pre + br + post, stops=[(19.0, "swap")])
    r_pass = Route("pass", pre + mid + post)
    zones = [
        Zone("branch", frozenset(x.id for x in br), clear_after=False),
        Zone("merge J", frozenset({"J"})),
    ]
    tm = TrafficManager(zones, lookahead=16)
    tm.add_agv("docker", r_dock, 19.0, 5.3, 0)  # train 13.7..19.0, all inside br
    tm.update("docker", 19.0, 0)
    tm.add_agv("passer", r_pass, 6.0, 5.3, 0)
    g = tm.step(0)
    assert g["docker"].until == 19.0
    assert g["passer"].until >= 21.5 and {"m0", "m1", "J", "q0"} <= set(tm.locks_of("passer"))


def test_a_branch_takes_one_agv():
    pre = line("p", 2)
    br = line("br", 2, 3.0, branch=True)
    r = Route("dock", pre + br + line("q", 2), stops=[(17.5, "swap")])
    tm = TrafficManager([Zone("branch", frozenset({"br0", "br1"}), clear_after=False)], lookahead=12)
    tm.add_agv("in", r, 17.5, 5.3, 0)
    tm.update("in", 17.5, 0)
    tm.add_agv("next", r, 5.0, 1.6, 0)
    g = tm.step(0)
    assert g["next"].until == 12.0 and g["next"].waiting_on in ("br0", "br1")


def test_a_quiet_agv_keeps_its_release_and_its_sections_but_gets_nothing_new():
    r = Route("r", line("m", 10))
    tm = TrafficManager(lookahead=12, stale_after=3)
    tm.add_agv("a", r, 3.0, 1.6, 0)
    before = tm.step(0)["a"].until
    g = tm.step(10)  # silent for 10 s
    assert g["a"].hold and g["a"].until == before
    assert set(tm.locks_of("a")) == {"m0", "m1", "m2"}
    tm.update("a", 14.0, 11)  # it drove on to its release while offline: allowed, not an overrun
    assert tm.agvs["a"].overruns == 0
    g = tm.step(11)
    assert not g["a"].hold and g["a"].until > before


def test_bad_localization_holds_the_release():
    r = Route("r", line("m", 10))
    tm = TrafficManager(lookahead=12)
    tm.add_agv("a", r, 3.0, 1.6, 0)
    before = tm.step(0)["a"].until
    tm.update("a", 4.0, 1, loc_ok=False)
    g = tm.step(1)
    assert g["a"].hold and g["a"].until == before


def test_a_wait_for_cycle_is_reported():
    r1 = Route("r1", [Section("A", 6), Section("B", 6)])
    r2 = Route("r2", [Section("B2", 6), Section("A2", 6)])
    tm = TrafficManager()
    tm.add_agv("x", r1, 5.0, 1.6, 0)
    tm.add_agv("y", r2, 5.0, 1.6, 0)
    # force a cycle by hand: x wants y's section and y wants x's
    tm.agvs["x"].waiting_on, tm.agvs["y"].waiting_on = "B2", "A"
    assert tm.deadlocks() == [["x", "y"]]


def test_vda_release_grows_never_shrinks_and_counts_updates():
    nodes = [{"nodeId": f"n{k}", "sequenceId": 2 * k} for k in range(5)]
    edges = [{"edgeId": f"e{k}", "sequenceId": 2 * k + 1} for k in range(4)]
    order = {"orderId": "o", "orderUpdateId": 0, "nodes": nodes, "edges": edges}
    s = [0, 6, 12, 18, 24]
    assert released_count(s, 13.0) == 3
    o1, changed = apply_release(order, s, 13.0)
    assert changed and [n["released"] for n in o1["nodes"]] == [True, True, True, False, False]
    assert [e["released"] for e in o1["edges"]] == [True, True, False, False]
    assert o1["orderUpdateId"] == 0  # first send
    o2, changed = apply_release(o1, s, 5.0)  # a smaller grant must not take nodes back
    assert not changed and sum(n["released"] for n in o2["nodes"]) == 3
    o3, changed = apply_release(o2, s, 24.0)
    assert changed and o3["orderUpdateId"] == 1 and all(e["released"] for e in o3["edges"])


def test_goodyear_routes_zones_and_pull_ins():
    for name in gy.LINES:
        r = gy.route(name)
        assert r.spans[0].id.startswith("home_down") and r.spans[-1].id.startswith("h23")
        assert [label for _, label in r.stops] == ["hook", f"swap {name}", "paint drop"]
    assert abs(gy.route("VMI1").length - 226.9) < 2.0  # the proposal's loop
    names = {z.name for z in gy.zones()}
    assert {"spur crossing", "merge corr_a#0", "merge up_a#0"} <= names
    assert all(ok for _, _, ok in gy.pull_in_report())


def test_goodyear_three_agvs_two_hours_with_wifi_drops():
    from fleet.sim import run

    r = run(v=0.7, hours=2.0, seed=3, dropouts=True)
    assert not r["violations"], r["violations"][:3]
    assert not r["deadlocks"] and not r["stuck"] and r["overruns"] == 0
    assert r["trips"] >= 0.9 * (r["calls"] - r["unserved"]) and r["resp_p95"] < 20


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        fn()
        print(f"ok  {name}")
    print(f"{len(tests)} tests passed")
