"""
core/cycle_timer.py — cycle time homepost -> homepost (HOME page + CSV)
=======================================================================
A cycle starts when AUTO is started (START / G) at the homepost and ends when
the AGV reaches the homepost again and AUTO ends there (tag 0000 or the
marker pair, mode_manager sets state.last_run_end = "homepost").

* The cycle time is wall-clock time: station stops, lidar stops, pauses and
  an emergency in between are all inside it.
* AUTO stopped on the way (RESET, emergency, system error, fleet cancel) and
  started again: the same cycle goes on and is marked INTERRUPTED. A START
  after the AGV ended at the homepost always opens a new cycle; an open cycle
  older than MAX_OPEN_S is dropped.
* Every finished cycle goes to logs/cycle_times.csv (one line per cycle);
  today's cycles are read back at start-up, so the HOME statistics survive a
  restart.
"""

import asyncio
import csv
import datetime
import logging
import os
import time

import config

logger = logging.getLogger(__name__)

CSV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "cycle_times.csv")
FIELDS = ["date", "start", "end", "seconds", "line", "interrupted"]
MAX_OPEN_S = 4 * 3600.0
HISTORY = 50


class CycleTimer:
    def __init__(self, state, csv_path=CSV_PATH):
        self.state = state
        self.csv_path = csv_path
        self.open = None            # {"t0": epoch, "line": str, "interrupted": bool}
        self.cycles = []            # finished, oldest first: {date, start, end, seconds, line, interrupted}
        self._mode = None
        self._load_today()

    # ── CSV ──────────────────────────────────────────────────────────────────
    def _load_today(self):
        today = datetime.date.today().isoformat()
        try:
            with open(self.csv_path, newline="") as f:
                for r in csv.DictReader(f):
                    if r.get("date") == today:
                        self.cycles.append({"date": r["date"], "start": r["start"], "end": r["end"],
                                            "seconds": float(r["seconds"]), "line": r.get("line", ""),
                                            "interrupted": r.get("interrupted") in ("1", "True", "true")})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError) as e:
            logger.warning("[CYCLE] %s not read: %s", self.csv_path, e)
        self.cycles = self.cycles[-HISTORY:]

    def _append_csv(self, c):
        try:
            os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
            new = not os.path.exists(self.csv_path)
            with open(self.csv_path, "a", newline="") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                if new:
                    w.writeheader()
                w.writerow({**c, "seconds": f"{c['seconds']:.1f}", "interrupted": int(c["interrupted"])})
        except OSError as e:
            logger.warning("[CYCLE] cannot write %s: %s", self.csv_path, e)

    # ── logic ────────────────────────────────────────────────────────────────
    def update(self, now=None):
        """Call often (every ~0.1 s). Follows the mode changes of mode_manager."""
        now = time.time() if now is None else now
        s = self.state
        mode = s.current_mode
        if self.open and now - self.open["t0"] > MAX_OPEN_S:
            logger.info("[CYCLE] open cycle older than %.0f h dropped", MAX_OPEN_S / 3600)
            self.open = None
        if mode != self._mode:
            prev, self._mode = self._mode, mode
            if mode == "running" and prev != "running":
                if self.open is None:
                    self.open = {"t0": now, "line": config.cabang_label(s.selected_fork_target),
                                 "interrupted": False}
                    logger.info("[CYCLE] start (line %s)", self.open["line"])
                else:
                    self.open["interrupted"] = True
                    logger.info("[CYCLE] AUTO again - the cycle started %.0f s ago goes on (interrupted)",
                                now - self.open["t0"])
            elif prev == "running" and self.open is not None:
                if getattr(s, "last_run_end", None) == "homepost":
                    self._close(now)
                else:
                    self.open["interrupted"] = True
        if self.open is not None and mode == "running":
            self.open["line"] = config.cabang_label(s.selected_fork_target)

    def _close(self, now):
        o, self.open = self.open, None
        t0 = datetime.datetime.fromtimestamp(o["t0"])
        t1 = datetime.datetime.fromtimestamp(now)
        c = {"date": t1.date().isoformat(), "start": t0.strftime("%H:%M:%S"), "end": t1.strftime("%H:%M:%S"),
             "seconds": round(now - o["t0"], 1), "line": o["line"], "interrupted": o["interrupted"]}
        self.cycles.append(c)
        self.cycles = self.cycles[-HISTORY:]
        self._append_csv(c)
        logger.info("[CYCLE] homepost -> homepost %s (%s)%s", fmt(c["seconds"]), c["line"],
                    " INTERRUPTED" if c["interrupted"] else "")

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        today = datetime.date.today().isoformat()
        done = [c for c in self.cycles if c["date"] == today]
        clean = [c["seconds"] for c in done if not c["interrupted"]]
        return {
            "running": self.open is not None,
            "current_s": round(now - self.open["t0"], 1) if self.open else None,
            "current_line": self.open["line"] if self.open else None,
            "current_interrupted": bool(self.open and self.open["interrupted"]),
            "last": done[-1] if done else None,
            "count_today": len(done),
            "avg_today_s": round(sum(clean) / len(clean), 1) if clean else None,
            "best_today_s": min(clean) if clean else None,
            "worst_today_s": max(clean) if clean else None,
            "history": list(reversed(done[-10:])),
        }


def fmt(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}" if sec < 3600 else f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


async def cycle_timer_task(state):
    """main.py task: keeps state.cycle (for /api/state and HOME) up to date."""
    timer = CycleTimer(state)
    state.cycle_timer = timer
    logger.info("[CYCLE] cycle time homepost -> homepost on (%d cycles today, CSV %s)",
                len(timer.cycles), timer.csv_path)
    while True:
        timer.update()
        state.cycle = timer.snapshot()
        await asyncio.sleep(0.1)
