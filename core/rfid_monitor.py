"""
core/rfid_monitor.py — RFID "black box": every read, every tag pass, link events
================================================================================
The RFID driver (drivers/rfid_tcp.py) hands every frame it sends and receives to
one RfidMonitor. It keeps

  * the last BUFFER_S seconds of reads (tag, full EPC, RSSI, antenna, channel)
    and raw frames,
  * one record per tag PASS (the reads of one tag until it is gone for
    PASS_GAP_S): reads, time under the reader, best RSSI, and what the AGV was
    doing (mode, speed mode, commanded speed, selected branch),
  * per-tag statistics: passes, fewest reads in one pass, weak passes,
  * link counters (connects, link losses, other frames, bytes not understood)
    and a log of link events.

A pass with WEAK_READS reads or fewer is "weak": one read more lost and the AGV
would have missed that tag. Passes go to a daily CSV (logs/rfid/passes_*.csv)
and a weak pass or a lost link saves a snapshot text file (logs/rfid/rfid_*.txt);
rfid_watch() does that. RFID page: /rfid.

Pure apart from the file writers: the caller supplies time.
"""

from __future__ import annotations

import csv
import os
import time
from collections import deque


def parse_read(frame: bytes):
    """(tag, epc_hex, rssi, antenna, channel) of an inventory report, None for
    any other frame. Layout: CF addr 00 01 LEN status RSSI(2) ant ch EPClen EPC
    CRC(2); RSSI is a signed int16 in 0.1 dBm; the AGV tag ID is EPC bytes 2-3
    (frame[13:15])."""
    if len(frame) < 17 or (frame[2] << 8 | frame[3]) != 0x0001 or frame[5] != 0x00:
        return None
    epc_len = frame[10]
    epc = frame[11:min(11 + epc_len, len(frame) - 2)]
    rssi = int.from_bytes(frame[6:8], "big", signed=True) / 10.0   # 0.1 dBm units -> dBm
    return frame[13:15].hex().upper(), epc.hex().upper(), rssi, frame[8], frame[9]


def context(state) -> dict:
    """What the AGV was doing, stored with each pass (v = ramp target speed m/s)."""
    v = getattr(state, "target_speed", None)
    return {"mode": getattr(state, "current_mode", None), "speed": getattr(state, "speed_mode", None),
            "v": None if v is None else round(float(v), 2), "branch": getattr(state, "selected_fork_target", None)}


class _Pass:
    __slots__ = ("tag", "first", "last", "wall", "reads", "rssi_best", "rssi_sum", "ants", "ctx")

    def __init__(self, tag, t, wall, rssi, ant, ctx):
        self.tag, self.first, self.last, self.wall = tag, t, t, wall
        self.reads, self.rssi_best, self.rssi_sum = 0, rssi, 0
        self.ants, self.ctx = set(), ctx


class RfidMonitor:
    def __init__(self, buffer_s: float = 60.0, pass_gap_s: float = 1.0, weak_reads: int = 1,
                 max_reads: int = 5000, known_tags=None) -> None:
        self.buffer_s = buffer_s
        self.pass_gap_s = pass_gap_s
        self.weak_reads = weak_reads
        self.known = set(known_tags or [])
        self.reads: deque = deque(maxlen=max_reads)      # (t, tag, epc, rssi, ant, ch)
        self.frames: deque = deque(maxlen=400)           # (t, "RX"/"TX", bytes, note)
        self.passes: deque = deque(maxlen=300)           # finished passes (dicts), oldest first
        self.events: deque = deque(maxlen=200)           # (t, text)
        self.tags: dict = {}                             # tag -> stats dict
        self.open: dict = {}                             # tag -> _Pass still under the reader
        self.counts = {"reads": 0, "passes": 0, "weak_passes": 0, "other_frames": 0,
                       "bytes_rx": 0, "bytes_framed": 0, "connects": 0, "link_lost": 0}
        self.connected = False
        self.address = ""
        self.last_frame = None
        self.last_tag = None
        self._last_fail, self._last_fail_t = None, -1e9
        self._raw_t = -1e9
        self.rssi_unit = "dBm"          # TZBOT: "/28" (strength 0-28)
        self.new_passes: list = []      # finished since the last take_finished() (for CSV / snapshots)

    # ── from the driver ─────────────────────────────────────────────────────
    def link_up(self, t: float, address: str) -> None:
        self.connected, self.address = True, address
        self.counts["connects"] += 1
        self.event(t, f"connected to {address}")

    def link_down(self, t: float, why: str) -> None:
        if self.connected:
            self.counts["link_lost"] += 1
            self.event(t, f"link lost: {why}")
        elif (why, self.address) != self._last_fail or t - self._last_fail_t > 60.0:
            self.event(t, f"connect failed: {why}")   # repeated every 2 s while offline: log once a minute
            self._last_fail, self._last_fail_t = (why, self.address), t
        self.connected = False

    def event(self, t: float, text: str) -> None:
        self.events.append((t, text))

    def on_tx(self, t: float, data: bytes, note: str = "") -> None:
        self.frames.append((t, "TX", bytes(data), note))

    def on_bytes(self, n: int) -> None:
        self.counts["bytes_rx"] += n

    def on_frame(self, t: float, frame: bytes, ctx: dict | None = None, wall: float | None = None):
        """Every valid frame from the reader. Returns the parsed read or None."""
        self.last_frame = t
        self.counts["bytes_framed"] += len(frame)
        r = parse_read(frame)
        if r is None:
            self.counts["other_frames"] += 1
            self.frames.append((t, "RX", bytes(frame), "not a tag read"))
            return None
        tag, epc, rssi, ant, ch = r
        return self.on_read(t, tag, epc, rssi, ant, ch, ctx, wall, frame=frame, note=f"tag {tag}", counted=True)

    def on_raw(self, t: float, data: bytes, note: str = "") -> None:
        """A reader frame that is not a tag read (TZBOT heartbeat with no tag,
        its second frame...). Counted; kept in the frame list at most once per
        second so they do not push the tag reads out."""
        self.last_frame = t
        self.counts["bytes_framed"] += len(data)
        self.counts["other_frames"] += 1
        if t - self._raw_t >= 1.0:
            self._raw_t = t
            self.frames.append((t, "RX", bytes(data), note + " (1 per s shown)"))

    def on_read(self, t: float, tag: str, epc: str, rssi, ant: int, ch: int, ctx: dict | None = None,
                wall: float | None = None, frame: bytes | None = None, note: str = "", counted: bool = False):
        """One tag read (any reader type). rssi: dBm (Chafon) or strength 0-28 (TZBOT)."""
        self.last_frame = t
        if frame is not None:
            if not counted:
                self.counts["bytes_framed"] += len(frame)
            self.frames.append((t, "RX", bytes(frame), note or f"tag {tag}"))
        r = (tag, epc, rssi, ant, ch)
        self.counts["reads"] += 1
        self.reads.append((t, tag, epc, rssi, ant, ch))
        self.last_tag = tag
        p = self.open.get(tag)
        if p is None or t - p.last > self.pass_gap_s:
            if p is not None:
                self._close(p)
            p = self.open[tag] = _Pass(tag, t, time.time() if wall is None else wall, rssi, ant, ctx or {})
        p.reads += 1
        p.last = t
        p.rssi_best = max(p.rssi_best, rssi)
        p.rssi_sum += rssi
        p.ants.add(ant)
        return r

    def tick(self, t: float) -> None:
        """Close the passes of tags not read for pass_gap_s (call ~10x per s)."""
        for tag, p in list(self.open.items()):
            if t - p.last > self.pass_gap_s:
                del self.open[tag]
                self._close(p)

    def _close(self, p: _Pass) -> None:
        weak = p.reads <= self.weak_reads
        rec = {"wall": p.wall, "t": p.first, "tag": p.tag, "reads": p.reads,
               "dur_s": round(p.last - p.first, 3),
               "rssi_best": round(p.rssi_best, 1), "rssi_avg": round(p.rssi_sum / p.reads, 1),
               "ant": ",".join(str(a) for a in sorted(p.ants)),
               "weak": weak, "known": (p.tag in self.known) if self.known else None, **p.ctx}
        self.passes.append(rec)
        self.new_passes.append(rec)
        self.counts["passes"] += 1
        if weak:
            self.counts["weak_passes"] += 1
            self.event(p.last, f"WEAK pass: tag {p.tag} only {p.reads} read(s)")
        s = self.tags.get(p.tag)
        if s is None:
            s = self.tags[p.tag] = {"passes": 0, "reads": 0, "min_reads": p.reads, "weak": 0,
                                    "rssi_best": p.rssi_best, "last_wall": p.wall}
        s["passes"] += 1
        s["reads"] += p.reads
        s["min_reads"] = min(s["min_reads"], p.reads)
        s["weak"] += 1 if weak else 0
        s["rssi_best"] = max(s["rssi_best"], p.rssi_best)
        s["last_wall"] = p.wall

    def take_finished(self) -> list:
        out, self.new_passes = self.new_passes, []
        return out

    def clear_stats(self, t: float) -> None:
        self.tags.clear()
        self.passes.clear()
        for k in ("reads", "passes", "weak_passes", "other_frames", "bytes_rx", "bytes_framed"):
            self.counts[k] = 0
        self.event(t, "statistics cleared")

    # ── views ───────────────────────────────────────────────────────────────
    def tag_table(self) -> list:
        out = []
        for tag, s in sorted(self.tags.items()):
            out.append({"tag": tag, "dec": int(tag, 16), "known": (tag in self.known) if self.known else None,
                        "passes": s["passes"], "reads": s["reads"], "min_reads": s["min_reads"],
                        "avg_reads": round(s["reads"] / s["passes"], 1), "weak": s["weak"],
                        "rssi_best": s["rssi_best"],
                        "last": time.strftime("%H:%M:%S", time.localtime(s["last_wall"]))})
        return out

    def recent_reads(self, now: float, n: int = 80) -> list:
        return [{"t": round(t - now, 3), "tag": tag, "epc": epc, "rssi": rssi, "ant": ant, "ch": ch}
                for t, tag, epc, rssi, ant, ch in list(self.reads)[-n:]]

    def recent_passes(self, n: int = 100) -> list:
        out = []
        for p in list(self.passes)[-n:]:
            out.append({**p, "time": time.strftime("%H:%M:%S", time.localtime(p["wall"]))})
        return out

    def summary(self, now: float) -> dict:
        return {"connected": self.connected, "address": self.address,
                "last_frame_s": None if self.last_frame is None else round(now - self.last_frame, 1),
                "last_tag": self.last_tag, "counts": dict(self.counts), "rssi_unit": self.rssi_unit,
                "under_reader": [{"tag": p.tag, "reads": p.reads} for p in self.open.values()],
                "events": [{"t": round(t - now, 1), "text": x} for t, x in list(self.events)[-20:]]}

    def snapshot_text(self, now: float, reason: str, wall: float, context_line: str = "") -> str:
        lines = [f"# KIM2A RFID snapshot — {reason}",
                 f"# saved {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(wall))}, "
                 f"last {self.buffer_s:.0f} s; t = seconds relative to the save",
                 f"# link: {'connected' if self.connected else 'NOT CONNECTED'} {self.address}",
                 "# counts: " + ", ".join(f"{k}={v}" for k, v in self.counts.items()),
                 f"# weak pass = {self.weak_reads} read(s) or fewer; a pass ends {self.pass_gap_s:.1f} s after the last read"]
        if context_line:
            lines.append(f"# AGV: {context_line}")
        lines += ["#", "# tag passes (newest last): time | tag | reads | s under reader | RSSI best/avg | ant | mode speed v branch"]
        for p in self.passes:
            if now - p["t"] <= self.buffer_s:
                lines.append(f"#   {time.strftime('%H:%M:%S', time.localtime(p['wall']))} | {p['tag']} | {p['reads']:3d}"
                             f"{' WEAK' if p['weak'] else '     '} | {p['dur_s']:5.2f} | {p['rssi_best']}/{p['rssi_avg']} | "
                             f"{p['ant']} | {p.get('mode')} {p.get('speed')} {p.get('v')} {p.get('branch')}")
        lines += ["#", "# per tag: tag | passes | reads | fewest reads in a pass | weak passes | best RSSI"]
        for r in self.tag_table():
            lines.append(f"#   {r['tag']} | {r['passes']:4d} | {r['reads']:6d} | {r['min_reads']:3d} | {r['weak']:3d} | {r['rssi_best']}")
        lines += ["#", "# events:"]
        for t, x in self.events:
            if now - t <= max(self.buffer_s, 60):
                lines.append(f"#   {t - now:9.3f}  {x}")
        lines += ["#", "#       t  dir  frame                                              note"]
        for t, d, data, note in self.frames:
            if now - t <= self.buffer_s:
                lines.append(f"{t - now:9.3f}  {d:<3}  {data.hex(' ').upper():<50} {note}".rstrip())
        return "\n".join(lines) + "\n"


def save_snapshot(mon: RfidMonitor, folder: str, reason: str, context_line: str = "", keep: int = 50) -> str:
    """Write a snapshot file and prune the oldest beyond `keep`. Returns the file name."""
    os.makedirs(folder, exist_ok=True)
    wall = time.time()
    slug = "".join(c if c.isalnum() else "_" for c in reason.lower())[:40].strip("_")
    name = time.strftime("rfid_%Y%m%d_%H%M%S", time.localtime(wall)) + f"_{slug}.txt"
    with open(os.path.join(folder, name), "w") as f:
        f.write(mon.snapshot_text(time.monotonic(), reason, wall, context_line))
    files = sorted(x for x in os.listdir(folder) if x.startswith("rfid_") and x.endswith(".txt"))
    for old in files[:-keep] if keep > 0 else []:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass
    return name


CSV_FIELDS = ["date", "time", "tag", "dec", "reads", "weak", "dur_s", "rssi_best", "rssi_avg", "ant",
              "mode", "speed", "v", "branch", "in_profile"]


def append_passes_csv(folder: str, passes: list, keep_days: int = 60) -> None:
    """One row per pass in folder/passes_YYYYMMDD.csv (one file per day)."""
    if not passes:
        return
    os.makedirs(folder, exist_ok=True)
    by_day: dict = {}
    for p in passes:
        by_day.setdefault(time.strftime("%Y%m%d", time.localtime(p["wall"])), []).append(p)
    for day, rows in by_day.items():
        path = os.path.join(folder, f"passes_{day}.csv")
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(CSV_FIELDS)
            for p in rows:
                w.writerow([time.strftime("%Y-%m-%d", time.localtime(p["wall"])),
                            time.strftime("%H:%M:%S", time.localtime(p["wall"])), p["tag"], int(p["tag"], 16),
                            p["reads"], int(p["weak"]), p["dur_s"], p["rssi_best"], p["rssi_avg"], p["ant"],
                            p.get("mode"), p.get("speed"), p.get("v"), p.get("branch"),
                            "" if p.get("known") is None else int(p["known"])])
    files = sorted(x for x in os.listdir(folder) if x.startswith("passes_") and x.endswith(".csv"))
    for old in files[:-keep_days] if keep_days > 0 else []:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass


def profile_tags(sequences) -> set:
    """Every tag a sequence in the profile reacts to."""
    out = set()
    for seq in sequences:
        trig = seq.get("trigger", {})
        tag = trig.get("rfid_tag")
        if isinstance(tag, str):
            out.add(tag.upper())
        elif isinstance(tag, list):
            out.update(str(x).upper() for x in tag)
    return out
