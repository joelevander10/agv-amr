"""
core/can_monitor.py — CAN "black box": every frame in and out, and what went wrong
=================================================================================
The CAN drivers (drivers/can_mgs1600.py, drivers/can_encoder.py) hand every
received and sent frame to one CanMonitor. It keeps

  * the last BUFFER_S seconds of frames (time, RX/TX, id, data),
  * per-id counters: frames, rate, longest gap between frames,
  * error counters: CAN error frames, send failures, short/garbled MGS1600
    frames, link losses (driver reconnects), gaps longer than GAP_S,
  * a log of link events (connected, lost, exceptions).

snapshot(reason) freezes all of that into a text file under logs/can/, in a
candump-like format, so a stop can be explained afterwards: was the MGS1600
still talking when the AGV stopped, did a frame go missing, did the adapter
drop out? The trigger logic (when the AGV stops) lives in can_watch().

Pure apart from save(): the caller supplies time.
"""

from __future__ import annotations

import os
import time
from collections import deque

# Known identifiers on the KIM2A bus, for readable listings. NAMES is filled at
# run time (e.g. the TZBOT RFID reader once its CAN ID is found).
NAMES: dict = {}


def id_name(cob_id: int, mgs_cob: int = 0x186) -> str:
    if cob_id in NAMES:
        return NAMES[cob_id]
    if cob_id == 0x000:
        return "NMT"
    if cob_id == mgs_cob:
        return "MGS1600 TPDO1"
    if cob_id == 0x080:
        return "SYNC"
    node = cob_id & 0x7F
    base = cob_id & 0x780
    names = {0x080: "EMCY", 0x180: "TPDO1", 0x280: "TPDO2", 0x380: "TPDO3", 0x480: "TPDO4",
             0x580: "SDO rx", 0x600: "SDO tx", 0x700: "heartbeat"}
    if base in names and node:
        return f"{names[base]} node {node}"
    return ""


class _IdStats:
    __slots__ = ("n", "first", "last", "max_gap", "dlc", "data")

    def __init__(self, t: float) -> None:
        self.n = 0
        self.first = t
        self.last = t
        self.max_gap = 0.0
        self.dlc = 0
        self.data = b""


class CanMonitor:
    def __init__(self, buffer_s: float = 10.0, gap_s: float = 0.5, max_frames: int = 6000,
                 mgs_cob: int = 0x186) -> None:
        self.buffer_s = buffer_s
        self.gap_s = gap_s
        self.mgs_cob = mgs_cob
        self.frames: deque = deque(maxlen=max_frames)   # (t, "RX"/"TX", id, bytes, note)
        self.events: deque = deque(maxlen=200)          # (t, text)
        self.rx: dict[int, _IdStats] = {}
        self.tx: dict[int, _IdStats] = {}
        self.errors = {"error_frames": 0, "send_failed": 0, "bad_frames": 0,
                       "link_lost": 0, "gaps": 0}
        self.connected = False
        self.channel = ""
        self.last_rx = None
        self._gap_open = False

    # ── from the drivers ────────────────────────────────────────────────────
    def on_rx(self, t: float, cob_id: int, data: bytes, error_frame: bool = False, note: str = "") -> None:
        if error_frame:
            self.errors["error_frames"] += 1
            self.frames.append((t, "ERR", cob_id, bytes(data), note or "CAN error frame"))
            return
        self._count(self.rx, t, cob_id, data)
        if self.last_rx is not None and t - self.last_rx > self.gap_s and self.connected:
            self.errors["gaps"] += 1
            self.event(t, f"no frame for {t - self.last_rx:.2f} s (gap > {self.gap_s:.2f} s)")
        self.last_rx = t
        self._gap_open = False
        self.frames.append((t, "RX", cob_id, bytes(data), note))

    def on_tx(self, t: float, cob_id: int, data: bytes, ok: bool = True, note: str = "") -> None:
        if not ok:
            self.errors["send_failed"] += 1
            note = (note + " " if note else "") + "SEND FAILED"
        self._count(self.tx, t, cob_id, data)
        self.frames.append((t, "TX", cob_id, bytes(data), note))

    def bad_frame(self, t: float, cob_id: int, data: bytes, why: str) -> None:
        self.errors["bad_frames"] += 1
        self.frames.append((t, "BAD", cob_id, bytes(data), why))

    def link_up(self, t: float, channel: str) -> None:
        self.connected, self.channel = True, channel
        self.last_rx = None
        self.event(t, f"connected on {channel}")

    def link_down(self, t: float, why: str) -> None:
        if self.connected:
            self.errors["link_lost"] += 1
        self.connected = False
        self.event(t, f"link lost: {why}")

    def event(self, t: float, text: str) -> None:
        self.events.append((t, text))

    def check_silence(self, t: float) -> bool:
        """Called periodically: True once when the bus has been silent > gap_s."""
        if not self.connected or self.last_rx is None or self._gap_open:
            return False
        if t - self.last_rx > self.gap_s:
            self._gap_open = True
            return True
        return False

    def _count(self, table, t, cob_id, data) -> None:
        s = table.get(cob_id)
        if s is None:
            s = table[cob_id] = _IdStats(t)
        elif s.n:
            s.max_gap = max(s.max_gap, t - s.last)
        s.n += 1
        s.last = t
        s.dlc = len(data)
        s.data = bytes(data)

    # ── views ───────────────────────────────────────────────────────────────
    def id_table(self, now: float, window_s: float = 2.0) -> list[dict]:
        recent: dict[tuple, int] = {}
        for t, d, cid, _data, _n in reversed(self.frames):
            if now - t > window_s:
                break
            recent[(d, cid)] = recent.get((d, cid), 0) + 1
        out = []
        for d, table in (("RX", self.rx), ("TX", self.tx)):
            for cid, s in sorted(table.items()):
                out.append({"dir": d, "id": f"{cid:03X}", "name": id_name(cid, self.mgs_cob), "n": s.n,
                            "rate_hz": round(recent.get((d, cid), 0) / window_s, 1),
                            "age_s": round(now - s.last, 2), "max_gap_s": round(s.max_gap, 3),
                            "last": s.data.hex(" ").upper()})
        return out

    def recent_frames(self, now: float, n: int = 60) -> list[dict]:
        rows = list(self.frames)[-n:]
        return [{"t": round(t - now, 3), "dir": d, "id": f"{cid:03X}", "name": id_name(cid, self.mgs_cob),
                 "data": data.hex(" ").upper(), "note": note} for t, d, cid, data, note in rows]

    def summary(self, now: float) -> dict:
        return {"connected": self.connected, "channel": self.channel,
                "silent_s": None if self.last_rx is None else round(now - self.last_rx, 2),
                "errors": dict(self.errors), "ids": self.id_table(now),
                "events": [{"t": round(t - now, 1), "text": x} for t, x in list(self.events)[-15:]]}

    def snapshot_text(self, now: float, reason: str, wall: float, context: str = "") -> str:
        """The last buffer_s seconds as text: header, counters, events, frames."""
        lines = [f"# KIM2A CAN snapshot — {reason}",
                 f"# saved {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(wall))}, "
                 f"last {self.buffer_s:.0f} s; t = seconds relative to the save",
                 f"# link: {'connected' if self.connected else 'NOT CONNECTED'} {self.channel}",
                 f"# errors: " + ", ".join(f"{k}={v}" for k, v in self.errors.items())]
        if context:
            lines.append(f"# AGV: {context}")
        lines.append("#")
        lines.append("# per id: dir id name | frames | rate (2 s) | age s | longest gap s | last data")
        for r in self.id_table(now):
            lines.append(f"#   {r['dir']} {r['id']} {r['name']:<18} | {r['n']:7d} | {r['rate_hz']:6.1f} Hz | "
                         f"{r['age_s']:6.2f} | {r['max_gap_s']:6.3f} | {r['last']}")
        lines.append("#")
        lines.append("# events:")
        for t, x in self.events:
            if now - t <= max(self.buffer_s, 60):
                lines.append(f"#   {t - now:9.3f}  {x}")
        lines.append("#")
        lines.append("#       t  dir   id  data                      note")
        for t, d, cid, data, note in self.frames:
            if now - t <= self.buffer_s:
                lines.append(f"{t - now:9.3f}  {d:<3} {cid:03X}  {data.hex(' ').upper():<24}  {note}".rstrip())
        return "\n".join(lines) + "\n"


def save_snapshot(mon: CanMonitor, folder: str, reason: str, context: str = "", keep: int = 50) -> str:
    """Write a snapshot file and prune the oldest beyond `keep`. Returns the file name."""
    os.makedirs(folder, exist_ok=True)
    wall = time.time()
    slug = "".join(c if c.isalnum() else "_" for c in reason.lower())[:40].strip("_")
    name = time.strftime("can_%Y%m%d_%H%M%S", time.localtime(wall)) + f"_{slug}.txt"
    with open(os.path.join(folder, name), "w") as f:
        f.write(mon.snapshot_text(time.monotonic(), reason, wall, context))
    files = sorted(x for x in os.listdir(folder) if x.startswith("can_") and x.endswith(".txt"))
    for old in files[:-keep] if keep > 0 else []:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass
    return name


class StopDetector:
    """Decides when the AGV 'stopped' in a way worth a CAN snapshot. Pure.

    Feed it the AGV state every tick; it returns a reason string once per event:
      left AUTO RUNNING (any reason: end of run, RESET, mode switch),
      EMERGENCY or SYSTEM ERROR raised,
      tape lost / MGS1600 sensor failure while RUNNING,
      the CAN bus silent for longer than the gap limit (from the monitor)."""

    def __init__(self) -> None:
        self.prev = None

    def update(self, mode, emergency, system_error, tape, sensor_fail, can_silent) -> list[str]:
        cur = {"mode": mode, "emg": bool(emergency), "err": bool(system_error),
               "tape": tape, "fail": bool(sensor_fail)}
        out = []
        p = self.prev
        if p is not None:
            if p["mode"] == "running" and mode != "running":
                out.append(f"left RUNNING ({mode})")
            if cur["emg"] and not p["emg"]:
                out.append("EMERGENCY")
            if cur["err"] and not p["err"]:
                out.append("SYSTEM ERROR")
            if mode == "running" and p["tape"] is True and tape is False:
                out.append("tape lost while RUNNING")
            if mode == "running" and cur["fail"] and not p["fail"]:
                out.append("MGS1600 sensor failure while RUNNING")
        if can_silent:
            out.append("CAN bus silent")
        self.prev = cur
        return out
