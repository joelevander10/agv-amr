"""Cycle times HP -> stop point -> HP (2026-12-03): amr_web.cycletime from RunState samples."""

from amr_web.cycletime import CycleTimer
from amr_web.eventlog import EventLog


def run(state, rid="run-1", premove=False, wait="", route="pos2"):
    return {
        "state_name": state,
        "run_id": rid,
        "route_id": route,
        "mission_id": "m-" + route,
        "premove": premove,
        "wait_name": wait,
    }


def pos_cycle(tm, t0=0.0, rid="run-1", route="pos2"):
    """START at the homepost, 2 s warning, a 5 s hold on the way, 60 s at POS 2, back home."""
    seq = [
        (0, run("EXECUTING", rid, premove=True, route=route)),
        (2, run("EXECUTING", rid, route=route)),  # leaves the homepost
        (10, run("BLOCKED", rid, route=route)),
        (15, run("EXECUTING", rid, route=route)),
        (40, run("WAITING", rid, wait="POS 2", route=route)),
        (98, run("EXECUTING", rid, premove=True, route=route)),  # Continue: the warning
        (100, run("EXECUTING", rid, route=route)),
        (150, run("DONE", rid, route=route)),
    ]
    out = None
    for t, r in seq:
        out = tm.feed(t0 + t, r) or out
    return out


def test_a_pos_cycle_is_hp_to_stop_the_stop_and_stop_to_hp():
    tm = CycleTimer(wall=lambda: 1_700_000_000.0)
    rec = pos_cycle(tm)
    assert rec["end"] == "DONE" and rec["route_id"] == "pos2"
    assert rec["legs"] == [
        {"from": "HP", "to": "POS 2", "s": 38.0, "hold_s": 5.0},  # 2 -> 40, the hold counted and shown
        {"from": "POS 2", "to": "HP", "s": 50.0, "hold_s": 0.0},
    ]
    assert rec["stops"] == [{"name": "POS 2", "s": 60.0}]  # 40 -> 100: the warning after Continue too
    assert rec["total_s"] == 148.0  # from leaving the homepost, not from START
    assert tm.count == 1 and tm.live(151)["last"] == rec and tm.live(151)["now"] is None


def test_the_live_timer_follows_the_leg_and_the_stop():
    tm = CycleTimer()
    tm.feed(0, run("EXECUTING", premove=True))
    assert tm.live(1)["now"] is None  # still in the warning: the cycle has not started
    tm.feed(2, run("EXECUTING"))
    tm.feed(10, run("BLOCKED"))
    now = tm.live(12)["now"]
    assert now["phase"] == "leg" and now["what"] == "HP → …" and now["s"] == 10.0 and now["hold_s"] == 2.0
    tm.feed(40, run("WAITING", wait="POS 2"))
    now = tm.live(55)["now"]
    assert (
        now["phase"] == "stop" and now["what"] == "at POS 2" and now["s"] == 15.0 and now["total_s"] == 53.0
    )


def test_a_fault_or_abort_is_kept_but_a_run_that_never_moved_is_not():
    tm = CycleTimer()
    tm.feed(0, run("EXECUTING", premove=True))
    assert tm.feed(1, run("READY")) is None and tm.history == []  # aborted in the warning
    tm.feed(10, run("EXECUTING", "run-2"))
    rec = tm.feed(30, run("FAULT", "run-2"))
    assert rec["end"] == "FAULT" and rec["legs"] == [
        {"from": "HP", "to": "(stopped)", "s": 20.0, "hold_s": 0.0}
    ]
    assert tm.feed(31, run("DONE", "run-2")) is None  # latched states after the end time nothing
    tm.feed(40, run("EXECUTING", "run-3"))
    tm.feed(50, run("WAITING", "run-3", wait="POS 1"))
    rec = tm.feed(70, run("EXECUTING", "run-4"))  # a new run while run-3 stood at its stop
    assert rec["end"] == "NEW_RUN" and rec["stops"] == [{"name": "POS 1", "s": 20.0}]


def test_a_plain_loop_has_one_leg_and_no_stop():
    tm = CycleTimer()
    tm.feed(0, run("EXECUTING", route="main"))
    rec = tm.feed(300, run("DONE", route="main"))
    assert rec["legs"] == [{"from": "HP", "to": "HP", "s": 300.0, "hold_s": 0.0}] and rec["stops"] == []


def test_history_survives_a_restart_and_the_report_averages_per_route(tmp_path):
    path = str(tmp_path / "logs" / "cycle_times.jsonl")
    tm = CycleTimer(EventLog(path))
    pos_cycle(tm, 0, "a")
    pos_cycle(tm, 1000, "b")
    pos_cycle(tm, 2000, "c", route="pos1")
    tm2 = CycleTimer(EventLog(path))
    assert [r["run_id"] for r in tm2.history] == ["a", "b", "c"]
    rep = tm2.report()
    assert [r["run_id"] for r in rep["cycles"]] == ["c", "b", "a"]  # newest first
    pos2 = next(s for s in rep["stats"] if s["route_id"] == "pos2")
    assert pos2["n"] == 2 and [c["name"] for c in pos2["cols"]] == [
        "HP → POS 2",
        "at POS 2",
        "POS 2 → HP",
        "total",
    ]
    assert pos2["cols"][0] == {"name": "HP → POS 2", "avg": 38.0, "min": 38.0, "max": 38.0}
    csv = tm2.csv().splitlines()
    assert csv[0].startswith(
        "started,route_id,mission_id,run_id,end,total_s,leg1_from,leg1_to,leg1_s,leg1_hold_s,stop1_name"
    )
    assert (
        len(csv) == 4 and ",pos2,m-pos2,a,DONE,148.0,HP,POS 2,38.0,5.0,POS 2,60.0,POS 2,HP,50.0,0.0" in csv[1]
    )
