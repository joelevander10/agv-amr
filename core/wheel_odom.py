"""
core/wheel_odom.py — two CANopen wheel encoders -> wheel angles and speeds
=========================================================================
Semi-trackless KIM2A fits an absolute encoder on each drive-wheel shaft (after
the 1:30 gearbox), like AMR New Gen. They share the CANable bus with the
MGS1600 (drivers/can_mgs1600.py is the one bus owner) and send their position
(object 0x6004) by TPDO1. This module turns those raw counts into what the map
sidecar needs: the cumulative wheel angle and speed per side.

Pure: the caller supplies the receive time.

    EncoderUnwrap   raw position (wraps at total_range) -> continuous counts + speed
    WheelPair       left + right unwraps, invert/scale per side, staleness
"""

from __future__ import annotations

import math
import struct


def decode_position(data: bytes, nbytes: int = 4) -> int:
    """TPDO1 payload -> raw position (little-endian, unsigned, first nbytes)."""
    if len(data) < nbytes:
        raise ValueError(f"TPDO too short: {len(data)} < {nbytes}")
    raw = bytes(data[:nbytes]) + b"\x00" * (4 - nbytes)
    return struct.unpack("<I", raw)[0]


class EncoderUnwrap:
    """Continuous count from a position that wraps at `total_range`.

    A jump of more than half the range between two frames is read as a wrap. The
    speed is a low-pass filtered difference (alpha = weight of the new sample)."""

    def __init__(self, total_range: int, alpha: float = 0.5) -> None:
        if total_range <= 0:
            raise ValueError("total_range must be > 0")
        self.total_range = int(total_range)
        self.alpha = float(alpha)
        self.count = 0          # continuous counts since the first frame
        self.speed = 0.0        # counts per second, filtered
        self._raw = None
        self._t = None
        self.frames = 0
        self.jumps = 0          # differences rejected as implausible

    def feed(self, raw: int, t: float, max_counts_per_s: float | None = None) -> None:
        raw = int(raw) % self.total_range
        if self._raw is None:
            self._raw, self._t = raw, t
            self.frames = 1
            return
        d = raw - self._raw
        half = self.total_range / 2
        if d > half:
            d -= self.total_range
        elif d < -half:
            d += self.total_range
        dt = t - self._t
        if dt > 0 and max_counts_per_s is not None and abs(d) / dt > max_counts_per_s:
            # A spike (bus glitch, a re-homed encoder): skip it but keep the new baseline.
            self.jumps += 1
            self._raw, self._t = raw, t
            return
        self.count += d
        if dt > 0:
            self.speed = (1 - self.alpha) * self.speed + self.alpha * (d / dt)
        self._raw, self._t = raw, t
        self.frames += 1

    @property
    def last_t(self):
        return self._t


class WheelPair:
    """Left and right wheel encoders -> wheel angle (rad) and speed (rad/s).

    invert_*: the encoder counts backwards when the AGV drives forward.
    scale_*:  calibration factor per wheel (straight-run test, 1.0 = nominal)."""

    def __init__(self, counts_per_rev: float, total_range: int,
                 invert_left: bool = False, invert_right: bool = False,
                 scale_left: float = 1.0, scale_right: float = 1.0,
                 timeout_s: float = 0.3, max_wheel_rad_s: float = 30.0) -> None:
        if counts_per_rev <= 0:
            raise ValueError("counts_per_rev must be > 0")
        self.rad_per_count = 2 * math.pi / float(counts_per_rev)
        self.left = EncoderUnwrap(total_range)
        self.right = EncoderUnwrap(total_range)
        self.sign_l = -1.0 if invert_left else 1.0
        self.sign_r = -1.0 if invert_right else 1.0
        self.scale_l = float(scale_left)
        self.scale_r = float(scale_right)
        self.timeout_s = float(timeout_s)
        self.max_counts_per_s = max_wheel_rad_s / self.rad_per_count

    def feed(self, side: str, raw: int, t: float) -> None:
        enc = self.left if side == "left" else self.right
        enc.feed(raw, t, self.max_counts_per_s)

    def valid(self, now: float) -> bool:
        return all(e.last_t is not None and e.frames >= 2 and now - e.last_t <= self.timeout_s
                   for e in (self.left, self.right))

    def angles(self) -> tuple[float, float]:
        return (self.sign_l * self.scale_l * self.left.count * self.rad_per_count,
                self.sign_r * self.scale_r * self.right.count * self.rad_per_count)

    def speeds(self) -> tuple[float, float]:
        return (self.sign_l * self.scale_l * self.left.speed * self.rad_per_count,
                self.sign_r * self.scale_r * self.right.speed * self.rad_per_count)

    def ground_speed(self, wheel_radius_m: float) -> float:
        vl, vr = self.speeds()
        return 0.5 * (vl + vr) * wheel_radius_m
