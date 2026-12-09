"""
core/lidar_watch.py — find out WHY the lidar stops the AGV, and filter blips
===========================================================================
Two pieces, both pure (the caller supplies time):

LidarEventLog
    Every DI sample from the DIO module goes through sample(). A lidar EVENT
    starts when any field (or the ready fault) becomes active and ends when all
    are clear again. Each closed event records: when, the worst field reached,
    the field sequence (e.g. outer>middle>inner>middle), how long it lasted,
    the AGV mode, speed mode, target speed, last RFID tag and whether the
    fields were being ignored (trolley station). Events shorter than blip_ms
    are marked BLIP: those are noise (reflections, dust, a loose DI wire)
    rather than a real object. The IO page shows the list; each event is also
    appended to logs/lidar_events.csv.

LidarFilter
    Optional: a field (or the ready fault) must be seen for hold_s without a
    break before the AGV reacts to it. Clearing is never delayed. hold_s = 0
    passes everything through (the old behaviour). Every millisecond of filter
    is also a millisecond of later braking: 50 ms at 0.8 m/s = 4 cm.
"""

from __future__ import annotations

import csv
import os
import time
from collections import deque

SEVERITY = {None: 0, "outer": 1, "middle": 2, "inner": 3, "fault": 4}


def zone_from_di(di, nc: bool, di_ready: int, di_inner: int, di_middle: int, di_outer: int):
    """Raw zone from one DI sample: "fault" | "inner" | "middle" | "outer" | None."""
    if di is None:
        return None

    def has(i):
        return 0 <= i < len(di)

    if has(di_ready) and not di[di_ready]:
        return "fault"

    def on(i):
        if not has(i):
            return False
        return (not di[i]) if nc else bool(di[i])

    if on(di_inner):
        return "inner"
    if on(di_middle):
        return "middle"
    if on(di_outer):
        return "outer"
    return None


class LidarFilter:
    def __init__(self, hold_s: float = 0.0) -> None:
        self.hold_s = hold_s
        self._out = None
        self._cand = None        # zone waiting to be confirmed
        self._since = None

    def update(self, raw, t: float):
        if self.hold_s <= 0:
            self._out, self._cand, self._since = raw, None, None
            return raw
        if SEVERITY[raw] <= SEVERITY[self._out]:
            # same or better: follow at once (never delay clearing)
            self._out, self._cand, self._since = raw, None, None
            return raw
        # worse than what the AGV reacts to now: confirm first
        if self._cand is None or SEVERITY[raw] < SEVERITY[self._cand]:
            self._cand, self._since = raw, t   # (a drop inside the candidate restarts its timer)
        elif SEVERITY[raw] > SEVERITY[self._cand]:
            self._cand = raw                  # escalate the candidate, keep the timer
        if t - self._since >= self.hold_s - 1e-9:
            self._out = self._cand
            self._cand, self._since = None, None
        return self._out


class LidarEventLog:
    def __init__(self, blip_ms: float = 150.0, keep: int = 500, csv_path: str | None = None) -> None:
        self.blip_ms = blip_ms
        self.events: deque = deque(maxlen=keep)
        self.csv_path = csv_path
        self.counts = {"outer": 0, "middle": 0, "inner": 0, "fault": 0, "blips": 0}
        self._cur = None          # open event
        self.raw = None

    def sample(self, zone, t_mono: float, t_wall: float, ctx: dict) -> dict | None:
        """Feed one DI sample's zone. Returns the event that just closed, if any."""
        self.raw = zone
        closed = None
        if zone is not None:
            if self._cur is None:
                self._cur = {"start_mono": t_mono, "start": t_wall, "worst": zone, "seq": [zone],
                             "ctx": dict(ctx)}
            else:
                if zone != self._cur["seq"][-1]:
                    self._cur["seq"].append(zone)
                if SEVERITY[zone] > SEVERITY[self._cur["worst"]]:
                    self._cur["worst"] = zone
                    self._cur["ctx"] = dict(ctx)     # context at the worst moment
        elif self._cur is not None:
            closed = self._close(t_mono)
        return closed

    def _close(self, t_mono: float) -> dict:
        c = self._cur
        self._cur = None
        dur = (t_mono - c["start_mono"]) * 1000.0
        blip = dur < self.blip_ms
        ev = {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(c["start"])) + f".{int(c['start'] % 1 * 1000):03d}",
              "worst": c["worst"], "seq": ">".join(c["seq"][:12]) + ("…" if len(c["seq"]) > 12 else ""),
              "ms": round(dur), "blip": blip, **{k: c["ctx"].get(k) for k in ("mode", "speed_mode", "speed", "tag", "ignored")}}
        self.events.append(ev)
        self.counts[c["worst"]] += 1
        if blip:
            self.counts["blips"] += 1
        if self.csv_path:
            self._append_csv(ev)
        return ev

    def clear(self) -> None:
        self.events.clear()
        self.counts = {k: 0 for k in self.counts}

    def open_event(self, t_mono: float) -> dict | None:
        if self._cur is None:
            return None
        return {"worst": self._cur["worst"], "seq": ">".join(self._cur["seq"][:12]),
                "ms": round((t_mono - self._cur["start_mono"]) * 1000)}

    def _append_csv(self, ev: dict) -> None:
        try:
            d = os.path.dirname(os.path.abspath(self.csv_path))
            os.makedirs(d, exist_ok=True)
            if os.path.exists(self.csv_path) and os.path.getsize(self.csv_path) > 2_000_000:
                os.replace(self.csv_path, self.csv_path + ".1")      # keep one old file
            new = not os.path.exists(self.csv_path)
            with open(self.csv_path, "a", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(ev.keys()))
                if new:
                    w.writeheader()
                w.writerow(ev)
        except OSError:
            pass
