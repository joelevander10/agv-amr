"""Wonsor LR-M020 navigation lidar: scan geometry, frame parsing, and a fake scanner. Pure.

Published specification (wonsor.com, LR-M020-□): 270° scan, 0.25° resolution,
15 Hz, 0.05-25 m range, ±3 cm accuracy, data and settings over Ethernet/Type-C.

    *** The Ethernet DATA PROTOCOL IS NOT PUBLISHED. ***
parse_frame() is the one place that must be written from Wonsor's protocol
document. Until then it raises ProtocolUnknown, and lrm020_node runs only in
`fake` mode (a synthetic room) or `replay` mode (a recorded capture, so the
parser can be developed against real bytes before the AGV is involved).

What parse_frame() must return for one complete revolution: a Scan with ranges
ordered from angle_min (-135°, right side) to angle_max (+135°, left side),
counter-clockwise, in metres; float('inf') for "no echo". If the device sends a
revolution in several packets, FrameAssembler collects them.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

ANGLE_MIN = math.radians(-135.0)
ANGLE_MAX = math.radians(135.0)
RESOLUTION = math.radians(0.25)
BEAMS = int(round((ANGLE_MAX - ANGLE_MIN) / RESOLUTION)) + 1      # 1081
SCAN_HZ = 15.0
RANGE_MIN = 0.05
RANGE_MAX = 25.0


class ProtocolUnknown(NotImplementedError):
    """parse_frame() has not been written yet: Wonsor's protocol document is needed."""


@dataclass
class Scan:
    ranges: list
    intensities: list = field(default_factory=list)
    angle_min: float = ANGLE_MIN
    angle_increment: float = RESOLUTION
    scan_time: float = 1.0 / SCAN_HZ
    range_min: float = RANGE_MIN
    range_max: float = RANGE_MAX

    @property
    def angle_max(self) -> float:
        return self.angle_min + self.angle_increment * (len(self.ranges) - 1)


def parse_frame(data: bytes) -> Scan | None:
    """One datagram / TCP chunk from the LR-M020 -> a full Scan, or None while a
    revolution is still incomplete.

    TODO(LR-M020 protocol): write this from Wonsor's Ethernet protocol document.
    Expected work: header/sync bytes, packet counter, start angle, range units
    (mm?), CRC, and whether intensities are sent. Add a recorded capture under
    test/data/ and a test that decodes it before running on the AGV."""
    raise ProtocolUnknown(
        "LR-M020 Ethernet data protocol not implemented: ask Wonsor for the protocol "
        "document or SDK, then write kim2a_loc/lrm020.py parse_frame(). Use mode:=fake meanwhile."
    )


def flip_if_upside_down(scan: Scan, upside_down: bool) -> Scan:
    """A lidar mounted upside down sees the world mirrored: reverse the beam order."""
    if not upside_down:
        return scan
    return Scan(list(reversed(scan.ranges)), list(reversed(scan.intensities)), scan.angle_min,
                scan.angle_increment, scan.scan_time, scan.range_min, scan.range_max)


def clamp_ranges(ranges, rmin: float = RANGE_MIN, rmax: float = RANGE_MAX) -> list:
    out = []
    for r in ranges:
        out.append(r if (r is not None and math.isfinite(r) and rmin <= r <= rmax) else float("inf"))
    return out


# ── fake scanner ────────────────────────────────────────────────────────────
@dataclass
class Box:
    """Axis-aligned rectangle obstacle in the world frame (x0 < x1, y0 < y1)."""
    x0: float
    y0: float
    x1: float
    y1: float


def _ray_box(ox, oy, dx, dy, b: Box) -> float:
    """Distance along the ray to the box, or inf (slab method)."""
    tmin, tmax = -math.inf, math.inf
    for o, d, lo, hi in ((ox, dx, b.x0, b.x1), (oy, dy, b.y0, b.y1)):
        if abs(d) < 1e-12:
            if o < lo or o > hi:
                return math.inf
            continue
        t1, t2 = (lo - o) / d, (hi - o) / d
        tmin, tmax = max(tmin, min(t1, t2)), min(tmax, max(t1, t2))
    if tmax < max(tmin, 0.0):
        return math.inf
    return tmin if tmin > 0 else (tmax if tmax > 0 else math.inf)


class FakeRoom:
    """A rectangular hall with walls (thin boxes) and a few columns. The scanner
    sits at the AGV pose given to scan(); noise in metres (1 sigma)."""

    def __init__(self, length: float = 30.0, width: float = 12.0, noise: float = 0.01, seed: int = 1) -> None:
        t = 0.2
        self.boxes = [Box(-t, -t, length + t, 0), Box(-t, width, length + t, width + t),
                      Box(-t, -t, 0, width + t), Box(length, -t, length + t, width + t),
                      Box(8, 3, 8.4, 3.4), Box(16, 8, 16.4, 8.4), Box(22, 3, 22.4, 3.4), Box(12, 5.5, 14, 6.5)]
        self.noise = noise
        self.rng = random.Random(seed)

    def scan(self, x: float, y: float, yaw: float, laser_x: float = 0.0, laser_y: float = 0.0,
             laser_yaw: float = 0.0, beams: int = BEAMS) -> Scan:
        lx = x + laser_x * math.cos(yaw) - laser_y * math.sin(yaw)
        ly = y + laser_x * math.sin(yaw) + laser_y * math.cos(yaw)
        inc = (ANGLE_MAX - ANGLE_MIN) / (beams - 1)
        ranges = []
        for i in range(beams):
            a = yaw + laser_yaw + ANGLE_MIN + i * inc
            dx, dy = math.cos(a), math.sin(a)
            r = min(_ray_box(lx, ly, dx, dy, b) for b in self.boxes)
            if math.isfinite(r):
                r += self.rng.gauss(0.0, self.noise)
            ranges.append(r)
        return Scan(clamp_ranges(ranges), [], ANGLE_MIN, inc)
