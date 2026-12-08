"""Wheel angles from the KIM2A controller -> body speed and an integrated odometry pose. Pure.

The controller sends cumulative wheel angles (rad, forward positive, already
inverted/scaled per wheel) and wheel speeds. The EKF (robot_localization) fuses
the body speed and the IMU yaw rate; the integrated pose here is published too
(pose covariance large) so the odometry can be inspected on its own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class Body:
    v: float        # m/s forward
    w: float        # rad/s, counter-clockwise positive


def body_speed(left_rad_s: float, right_rad_s: float, wheel_radius_m: float, track_m: float) -> Body:
    vl = left_rad_s * wheel_radius_m
    vr = right_rad_s * wheel_radius_m
    return Body(0.5 * (vl + vr), (vr - vl) / track_m)


class DiffOdom:
    """Integrates wheel-angle increments (midpoint rule). A reset of the angles on
    the controller side (CAN reconnect) shows as a large jump and is skipped."""

    def __init__(self, wheel_radius_m: float, track_m: float, max_step_m: float = 0.5) -> None:
        if wheel_radius_m <= 0 or track_m <= 0:
            raise ValueError("wheel_radius_m and track_m must be > 0")
        self.r = wheel_radius_m
        self.track = track_m
        self.max_step_m = max_step_m
        self.x = self.y = self.yaw = 0.0
        self._last = None
        self.resets = 0

    def update(self, left_rad: float, right_rad: float) -> tuple[float, float, float]:
        if self._last is None:
            self._last = (left_rad, right_rad)
            return self.x, self.y, self.yaw
        dl = (left_rad - self._last[0]) * self.r
        dr = (right_rad - self._last[1]) * self.r
        self._last = (left_rad, right_rad)
        if abs(dl) > self.max_step_m or abs(dr) > self.max_step_m:
            self.resets += 1
            return self.x, self.y, self.yaw
        ds = 0.5 * (dl + dr)
        dth = (dr - dl) / self.track
        mid = self.yaw + 0.5 * dth
        self.x += ds * math.cos(mid)
        self.y += ds * math.sin(mid)
        self.yaw = (self.yaw + dth + math.pi) % (2 * math.pi) - math.pi
        return self.x, self.y, self.yaw
