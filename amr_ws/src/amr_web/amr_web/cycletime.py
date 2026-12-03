"""Cycle times of route runs (owner request 2026-12-03): HP -> stop point -> HP. Pure.

The web adapter feeds every /amr/run_state sample (sent on every change, so the
transitions are timed to the message) and asks for the live timer and the history.

One run is cut into legs and stops:

  leg    the AMR drives: from the first EXECUTING after the pre-move warning (premove
         false) to the next WAITING (a wait step: "HP -> POS 2") or to DONE ("POS 2 -> HP").
         A hold on the way (BLOCKED: field, E-stop, controller; PAUSED) counts in the leg -
         it is part of the real cycle - and is also given on its own (hold_s).
  stop   at a wait step: from WAITING until the AMR moves again, so it includes the
         pre-move warning after Continue / START - the time the stop point costs.

A run that ends otherwise (FAULT, Abort, a new run, the layer replaced) is kept with its
`end` so a cycle that went wrong still shows, but only DONE cycles count in the averages.
The time before the first move (READY, the 2 s warning after START or a POS button) is not
part of any leg: the cycle starts when the AMR leaves the homepost.

Finished cycles go to `log` (an eventlog.EventLog: ~/.amr/logs/cycle_times.jsonl, size
rotated) and are read back at start, so the history survives a restart.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

HP = "HP"
KEEP = 500  # finished cycles kept in memory (the file keeps more)
STATS_LAST = 50  # the averages use each route's newest DONE cycles
HOLDS = ("BLOCKED", "PAUSED")


class CycleTimer:
    def __init__(self, log=None, wall: Callable[[], float] = time.time, keep: int = KEEP) -> None:
        self._log, self._wall, self._keep = log, wall, keep
        self._lock = threading.Lock()
        self._cur: dict | None = None  # the run being timed
        self.history: list[dict] = []
        self.count = 0  # cycles finished since start: the page refetches the history on a change
        if log is not None:
            try:
                self.history = [r for r in log.tail(keep) if isinstance(r, dict) and "legs" in r]
            except Exception:  # noqa: BLE001 - a bad file must not stop the web
                self.history = []

    # ---- feeding ----------------------------------------------------------------------

    def feed(self, t: float, run: dict | None) -> dict | None:
        """One RunState sample (as the adapter's dict, with state_name) at monotonic time t.
        Returns the cycle it finished, if any."""
        if not run:
            return None
        st = str(run.get("state_name", ""))
        rid = str(run.get("run_id", "") or "")
        with self._lock:
            done = None
            c = self._cur
            if c is not None and rid and rid != c["run_id"]:
                done = self._finish(t, "NEW_RUN")  # the old run never reached DONE
                c = None
            if c is None:
                if st != "EXECUTING" or not rid:
                    return done
                c = self._cur = {
                    "run_id": rid,
                    "route_id": str(run.get("route_id", "")),
                    "mission_id": str(run.get("mission_id", "")),
                    "started": None,
                    "t0": None,
                    "phase": "premove",
                    "legs": [],
                    "stops": [],
                    "leg_t0": None,
                    "from": HP,
                    "hold_t0": None,
                    "hold_s": 0.0,
                    "stop_t0": None,
                    "stop_name": "",
                }
            ph = c["phase"]
            if st == "EXECUTING" and not run.get("premove"):
                if ph == "premove":  # leaves the homepost
                    c["t0"] = c["leg_t0"] = t
                    c["started"] = self._wall()
                    c["phase"] = "leg"
                elif ph == "stop":  # moves on from a stop point
                    c["stops"].append({"name": c["stop_name"], "s": round(float(t) - c["stop_t0"], 1)})
                    c["leg_t0"], c["from"], c["hold_s"], c["hold_t0"] = t, c["stop_name"], 0.0, None
                    c["phase"] = "leg"
                elif ph == "leg" and c["hold_t0"] is not None:  # a hold ended
                    c["hold_s"] += t - c["hold_t0"]
                    c["hold_t0"] = None
            elif st in HOLDS:
                if ph == "leg" and c["hold_t0"] is None:
                    c["hold_t0"] = t
            elif st == "WAITING":
                if ph == "leg":
                    name = str(run.get("wait_name", "") or "") or f"stop {len(c['stops']) + 1}"
                    self._close_leg(c, t, name)
                    c["phase"], c["stop_t0"], c["stop_name"] = "stop", t, name
            elif st == "DONE":
                if ph == "leg":
                    self._close_leg(c, t, HP)
                    return self._finish(t, "DONE")
                return self._finish(t, "DONE") if c["legs"] else self._drop()
            elif st in ("FAULT", "IDLE", "READY"):
                return self._finish(t, "FAULT" if st == "FAULT" else "ABORTED")
            return done

    def _close_leg(self, c: dict, t: float, to: str) -> None:
        hold = c["hold_s"] + ((t - c["hold_t0"]) if c["hold_t0"] is not None else 0.0)
        leg_s = round(float(t) - c["leg_t0"], 1)
        c["legs"].append({"from": c["from"], "to": to, "s": leg_s, "hold_s": round(float(hold), 1)})
        c["hold_s"], c["hold_t0"] = 0.0, None

    def _drop(self) -> None:
        self._cur = None
        return None

    def _finish(self, t: float, end: str) -> dict | None:
        c, self._cur = self._cur, None
        if c is None or c["t0"] is None:
            return None  # never left the homepost: nothing to time
        if c["phase"] == "stop":  # ended while standing at a stop point
            c["stops"].append({"name": c["stop_name"], "s": round(float(t) - c["stop_t0"], 1)})
        elif c["phase"] == "leg" and end != "DONE":
            self._close_leg(c, t, "(stopped)")
        rec = {
            "run_id": c["run_id"],
            "route_id": c["route_id"],
            "mission_id": c["mission_id"],
            "started": round(c["started"], 1),
            "end": end,
            "legs": c["legs"],
            "stops": c["stops"],
            "total_s": round(float(t) - c["t0"], 1),
        }
        self.history.append(rec)
        del self.history[: -self._keep]
        self.count += 1
        if self._log is not None:
            try:
                self._log.append(rec)
            except Exception:  # noqa: BLE001 - best effort, never into a ROS callback
                pass
        return rec

    # ---- reading ----------------------------------------------------------------------

    def live(self, t: float) -> dict:
        """The running timer for the state poll: small, every poll."""
        with self._lock:
            c = self._cur
            last = self.history[-1] if self.history else None
            if c is None or c["t0"] is None:
                now = None
            else:
                if c["phase"] == "stop":
                    what, since = f"at {c['stop_name']}", c["stop_t0"]
                else:
                    what, since = f"{c['from']} → …", c["leg_t0"]
                hold = 0.0
                if c["phase"] == "leg":
                    hold = c["hold_s"] + ((t - c["hold_t0"]) if c["hold_t0"] is not None else 0.0)
                now = {
                    "route_id": c["route_id"],
                    "phase": c["phase"],
                    "what": what,
                    "s": round(float(t) - since, 1),
                    "hold_s": round(float(hold), 1),
                    "total_s": round(float(t) - c["t0"], 1),
                    "legs": list(c["legs"]),
                    "stops": list(c["stops"]),
                }
            return {"now": now, "last": last, "count": self.count}

    def report(self, limit: int = 30) -> dict:
        """The newest cycles (newest first) and per route the average / best / worst of each
        leg and stop over its newest STATS_LAST DONE cycles."""
        with self._lock:
            hist = list(self.history)
        by: dict[str, list[dict]] = {}
        for r in hist:
            if r.get("end") == "DONE":
                by.setdefault(r.get("route_id", ""), []).append(r)
        stats = []
        for rid in sorted(by):
            rows = by[rid][-STATS_LAST:]
            shape = _shape(rows[-1])  # the newest cycle's legs and stops decide the columns
            same = [r for r in rows if _shape(r) == shape]
            cols = []
            for k, (lf, lt) in enumerate(shape[0]):
                cols.append(_agg(f"{lf} → {lt}", [r["legs"][k]["s"] for r in same]))
                if k < len(shape[1]):
                    cols.append(_agg(f"at {shape[1][k]}", [r["stops"][k]["s"] for r in same]))
            cols.append(_agg("total", [r["total_s"] for r in same]))
            stats.append({"route_id": rid, "n": len(same), "cols": cols})
        return {"cycles": hist[::-1][:limit], "stats": stats}

    def csv(self) -> str:
        """Every cycle in memory, oldest first, one row per cycle: for a spreadsheet."""
        with self._lock:
            hist = list(self.history)
        n_leg = max((len(r["legs"]) for r in hist), default=0)
        head = ["started", "route_id", "mission_id", "run_id", "end", "total_s"]
        for k in range(n_leg):
            head += [f"leg{k + 1}_from", f"leg{k + 1}_to", f"leg{k + 1}_s", f"leg{k + 1}_hold_s"]
            if k < n_leg - 1:
                head += [f"stop{k + 1}_name", f"stop{k + 1}_s"]
        out = [",".join(head)]
        for r in hist:
            row = [
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.get("started") or 0)),
                r.get("route_id", ""),
                r.get("mission_id", ""),
                r.get("run_id", ""),
                r.get("end", ""),
                r.get("total_s", ""),
            ]
            for k in range(n_leg):
                lg = r["legs"][k] if k < len(r["legs"]) else {}
                row += [lg.get("from", ""), lg.get("to", ""), lg.get("s", ""), lg.get("hold_s", "")]
                if k < n_leg - 1:
                    sp = r["stops"][k] if k < len(r["stops"]) else {}
                    row += [sp.get("name", ""), sp.get("s", "")]
            out.append(",".join(_csv_cell(v) for v in row))
        return "\n".join(out) + "\n"


def _shape(r: dict) -> tuple[tuple, tuple]:
    return tuple((lg["from"], lg["to"]) for lg in r["legs"]), tuple(s["name"] for s in r["stops"])


def _agg(name: str, xs: list[float]) -> dict:
    return (
        {"name": name, "avg": round(sum(xs) / len(xs), 1), "min": min(xs), "max": max(xs)}
        if xs
        else {"name": name}
    )


def _csv_cell(v) -> str:
    s = str(v)
    return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n') else s
