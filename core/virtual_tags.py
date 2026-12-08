"""
core/virtual_tags.py — RFID tags as positions on the lidar map
==============================================================
Semi-trackless KIM2A keeps the tape and keeps every RFID sequence in the profile
exactly as it is. What changes is WHAT fires a tag: instead of (or as well as)
the RFID reader, a "virtual tag" fires when the AGV's map position crosses the
spot where that tag was read before. A broken, missing or wet tag no longer
stops a decision from happening.

Teaching is automatic. Every real RFID read made while the map position is
trusted adds one sample (the AGV's pose at that moment) to that tag's virtual
twin; after MIN_PASSES consistent samples the twin is ready to fire.

    TagTable    tag -> virtual twins (one per driving direction), teach, save/load
    Trigger     pose updates -> the tags whose taught spot was just crossed
    ShadowStats how far the map was from each real read (the accuracy check)
    Arbiter     which source acts on a tag, by mode:
                  off     the RFID reader only (map ignored)
                  shadow  the RFID reader acts; virtual fires are only logged
                  backup  whichever comes first acts; the second is dropped
                  live    the virtual twin acts; a real read acts only for a tag
                          that has no ready twin

Geometry: a twin stores x, y and the heading the AGV had when it read the tag.
"along" is the signed distance of the AGV past the twin along that heading
(+ = beyond it), "lateral" the distance beside it.

Pure: no I/O except the explicit to_json/from_json; the caller supplies time.
"""

from __future__ import annotations

import dataclasses
import math
from collections import deque

MODES = ("off", "shadow", "backup", "live")


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def mean_angle(angles) -> float:
    s = sum(math.sin(a) for a in angles)
    c = sum(math.cos(a) for a in angles)
    return math.atan2(s, c)


def along_lateral(x: float, y: float, cx: float, cy: float, cyaw: float) -> tuple[float, float]:
    dx, dy = x - cx, y - cy
    hx, hy = math.cos(cyaw), math.sin(cyaw)
    return dx * hx + dy * hy, -dx * hy + dy * hx


@dataclasses.dataclass
class Twin:
    tag: str
    x: float
    y: float
    yaw: float
    samples: list = dataclasses.field(default_factory=list)   # [[x, y, yaw, t], ...] newest last
    passes: int = 0
    outliers: int = 0
    spread_m: float = 0.0

    def ready(self, min_passes: int, max_spread_m: float) -> bool:
        return self.passes >= min_passes and self.spread_m <= max_spread_m

    def recompute(self) -> None:
        xs = [s[0] for s in self.samples]
        ys = [s[1] for s in self.samples]
        self.x = sum(xs) / len(xs)
        self.y = sum(ys) / len(ys)
        self.yaw = mean_angle([s[2] for s in self.samples])
        self.spread_m = max(math.hypot(s[0] - self.x, s[1] - self.y) for s in self.samples)

    def as_dict(self) -> dict:
        return {"tag": self.tag, "x": round(self.x, 4), "y": round(self.y, 4), "yaw": round(self.yaw, 5),
                "passes": self.passes, "outliers": self.outliers, "spread_m": round(self.spread_m, 4),
                "samples": [[round(v, 4) for v in s] for s in self.samples]}


class TagTable:
    """Taught twins per tag. A tag read in two directions gets two twins."""

    def __init__(self, max_samples: int = 10, same_direction_deg: float = 90.0,
                 reject_m: float = 0.5, min_passes_for_reject: int = 3) -> None:
        self.twins: dict[str, list[Twin]] = {}
        self.max_samples = max_samples
        self.same_dir = math.radians(same_direction_deg)
        self.reject_m = reject_m
        self.min_passes_for_reject = min_passes_for_reject
        self.map_name = ""

    def find(self, tag: str, yaw: float) -> Twin | None:
        best, best_d = None, None
        for tw in self.twins.get(tag, []):
            d = abs(wrap(yaw - tw.yaw))
            if d <= self.same_dir and (best_d is None or d < best_d):
                best, best_d = tw, d
        return best

    def teach(self, tag: str, x: float, y: float, yaw: float, t: float) -> tuple[Twin, bool]:
        """Add one real read. Returns (twin, accepted). A read far from an
        established twin is counted as an outlier and not averaged in."""
        tw = self.find(tag, yaw)
        if tw is None:
            tw = Twin(tag, x, y, yaw)
            self.twins.setdefault(tag, []).append(tw)
        elif tw.passes >= self.min_passes_for_reject and math.hypot(x - tw.x, y - tw.y) > self.reject_m:
            tw.outliers += 1
            return tw, False
        tw.samples.append([x, y, yaw, t])
        del tw.samples[:-self.max_samples]
        tw.passes += 1
        tw.recompute()
        return tw, True

    def clear(self, tag: str | None = None) -> int:
        if tag is None:
            n = sum(len(v) for v in self.twins.values())
            self.twins.clear()
            return n
        return len(self.twins.pop(tag, []))

    def all(self) -> list[Twin]:
        return [tw for tws in self.twins.values() for tw in tws]

    def to_json(self) -> dict:
        return {"version": 1, "map": self.map_name, "twins": [tw.as_dict() for tw in self.all()]}

    @classmethod
    def from_json(cls, doc: dict, **kw) -> "TagTable":
        tbl = cls(**kw)
        if doc.get("version") != 1:
            raise ValueError(f"virtual tag file version {doc.get('version')!r} != 1")
        tbl.map_name = str(doc.get("map", ""))
        for d in doc.get("twins", []):
            tw = Twin(str(d["tag"]), float(d["x"]), float(d["y"]), float(d["yaw"]),
                      [list(map(float, s)) for s in d.get("samples", [])],
                      int(d.get("passes", 0)), int(d.get("outliers", 0)), float(d.get("spread_m", 0.0)))
            if tw.samples:
                tw.recompute()
            tbl.twins.setdefault(tw.tag, []).append(tw)
        return tbl


class Trigger:
    """Fires a twin once each time the AGV drives past it.

    A twin ARMS while the AGV is behind it (along < -arm_m) on its heading and
    near its line; it FIRES once along >= -lead_m with the AGV within lateral_m
    and heading_deg. A pose jump that carries the AGV past the twin still fires
    if it lands no more than late_m beyond it; further than that is a MISS
    (logged, nothing fires): a big jump is not evidence of the spot."""

    def __init__(self, lateral_m: float = 0.3, heading_deg: float = 30.0, lead_m: float = 0.0,
                 arm_m: float = 1.0, late_m: float = 0.5, min_passes: int = 3, max_spread_m: float = 0.10) -> None:
        self.lateral_m = lateral_m
        self.heading = math.radians(heading_deg)
        self.lead_m = lead_m
        self.arm_m = arm_m
        self.late_m = late_m
        self.min_passes = min_passes
        self.max_spread_m = max_spread_m
        self._armed: set[int] = set()
        self.misses: deque = deque(maxlen=50)   # (tag, along, lateral)

    def reset(self) -> None:
        self._armed.clear()

    def update(self, table: TagTable, x: float, y: float, yaw: float) -> list[Twin]:
        fired = []
        for tw in table.all():
            if not tw.ready(self.min_passes, self.max_spread_m):
                continue
            key = id(tw)
            along, lat = along_lateral(x, y, tw.x, tw.y, tw.yaw)
            heading_ok = abs(wrap(yaw - tw.yaw)) <= self.heading
            near = abs(lat) <= self.lateral_m
            if key not in self._armed:
                if heading_ok and along < -self.arm_m and abs(lat) <= 3 * self.lateral_m and along > -10 * self.arm_m:
                    self._armed.add(key)
                continue
            if not heading_ok or abs(lat) > 3 * self.lateral_m:
                self._armed.discard(key)        # turned away / on another tape
                continue
            if along >= -self.lead_m:
                self._armed.discard(key)
                if along <= self.late_m and near:
                    fired.append(tw)
                else:
                    self.misses.append((tw.tag, round(along, 3), round(lat, 3)))
        return fired


class ShadowStats:
    """Along-track error of the map at each real read: + = the map says the AGV
    is already past the taught spot when the reader sees the tag."""

    def __init__(self, keep: int = 20) -> None:
        self.keep = keep
        self.per_tag: dict[str, deque] = {}

    def add(self, tag: str, along: float, lateral: float, t: float) -> None:
        self.per_tag.setdefault(tag, deque(maxlen=self.keep)).append((t, along, lateral))

    def summary(self) -> list[dict]:
        out = []
        for tag, rows in sorted(self.per_tag.items()):
            al = [r[1] for r in rows]
            out.append({"tag": tag, "n": len(rows), "last_mm": round(al[-1] * 1000),
                        "mean_mm": round(1000 * sum(al) / len(al)),
                        "max_abs_mm": round(1000 * max(abs(a) for a in al)),
                        "last_lat_mm": round(rows[-1][2] * 1000)})
        return out

    def worst_mm(self) -> int | None:
        s = self.summary()
        return max((r["max_abs_mm"] for r in s), default=None)


class Arbiter:
    """Decides whether a tag event (from the reader or the map) acts."""

    def __init__(self, mode: str = "shadow", dedupe_s: float = 3.0) -> None:
        self.set_mode(mode)
        self.dedupe_s = dedupe_s
        self._acted: dict[str, float] = {}

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
        self.mode = mode

    def decide(self, source: str, tag: str, t: float, has_ready_twin: bool) -> tuple[bool, str]:
        """source: "rfid" or "map". Returns (act, why)."""
        m = self.mode
        if source not in ("rfid", "map"):
            raise ValueError(f"unknown source {source!r}")
        other = "map" if source == "rfid" else "rfid"
        if source == "rfid" and m in ("off", "shadow"):
            act, why = True, f"rfid ({m})"
        elif source == "map" and m in ("off", "shadow"):
            act, why = False, f"map logged only ({m})"
        elif source == "rfid" and m == "live" and has_ready_twin:
            act, why = False, "rfid logged only (live: the map decides)"
        else:
            act = self._first(tag, t)
            if act:
                why = f"{source} ({m})" + (" - no map twin yet" if source == "rfid" and m == "live" else "")
            else:
                why = f"{source} duplicate ({other} acted first)"
        if act:
            self._acted[tag] = t
        return act, why

    def _first(self, tag: str, t: float) -> bool:
        last = self._acted.get(tag)
        return last is None or t - last > self.dedupe_s

    def is_duplicate(self, tag: str, t: float) -> bool:
        return not self._first(tag, t)
