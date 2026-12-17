"""Cycle time homepost -> homepost (core/cycle_timer.py)."""
import config
from core.cycle_timer import CycleTimer, fmt
from state import AMRState


def run(timer, st, mode, t, end=None):
    if end is not None:
        st.last_run_end = end
    st.current_mode = mode
    timer.update(now=t)


def test_normal_cycles_stats_and_csv(tmp_path):
    p = tmp_path / "cycle_times.csv"
    st = AMRState()
    st.selected_fork_target = "point_1"
    tm = CycleTimer(st, csv_path=str(p))
    run(tm, st, "armed", 0)
    t0 = 1_800_000_000.0                          # START at the homepost
    run(tm, st, "running", t0)
    assert tm.snapshot(now=t0 + 30)["running"] and tm.snapshot(now=t0 + 30)["current_s"] == 30
    run(tm, st, "armed", t0 + 312.4, end="homepost")
    run(tm, st, "running", t0 + 400)               # next trip
    run(tm, st, "armed", t0 + 690, end="homepost")
    sn = tm.snapshot(now=t0 + 700)
    assert not sn["running"] and sn["count_today"] in (0, 2)   # date of t0 may not be "today"
    assert [round(c["seconds"]) for c in tm.cycles] == [312, 290]
    assert tm.cycles[0]["line"] == config.cabang_label("point_1") and not tm.cycles[0]["interrupted"]
    rows = p.read_text().strip().splitlines()
    assert rows[0] == "date,start,end,seconds,line,interrupted" and len(rows) == 3


def test_interrupted_cycle_goes_on(tmp_path):
    st = AMRState()
    tm = CycleTimer(st, csv_path=str(tmp_path / "c.csv"))
    run(tm, st, "armed", 0)
    run(tm, st, "running", 100)
    run(tm, st, "emergency", 160)                 # emergency on the way
    run(tm, st, "armed", 200, end="reset")
    run(tm, st, "running", 230)                   # START again: same cycle
    run(tm, st, "armed", 400, end="homepost")
    assert len(tm.cycles) == 1 and tm.cycles[0]["seconds"] == 300 and tm.cycles[0]["interrupted"]


def test_today_reloaded_after_restart(tmp_path):
    import time
    p = tmp_path / "c.csv"
    st = AMRState()
    tm = CycleTimer(st, csv_path=str(p))
    now = time.time()
    run(tm, st, "armed", now - 200)
    run(tm, st, "running", now - 200)
    run(tm, st, "armed", now - 20, end="homepost")
    tm2 = CycleTimer(AMRState(), csv_path=str(p))  # AGV software restarted
    sn = tm2.snapshot()
    assert sn["count_today"] == 1 and sn["avg_today_s"] == 180.0 and sn["last"]["seconds"] == 180.0


def test_fmt():
    assert fmt(65) == "1:05" and fmt(3725) == "1:02:05"
