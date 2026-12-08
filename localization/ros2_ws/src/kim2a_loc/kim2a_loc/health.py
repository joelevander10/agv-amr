"""Is the map position trustworthy? AMCL covariance -> READY / CHECKING / LOST. Pure, clock-fed.

    NO_MAP     localisation mode, no initial pose given yet
    CHECKING   an initial pose was given (operator at the homepost, or the homepost
               was reached); waiting for `confirm_n` consecutive good AMCL updates
    READY      the pose may be used: virtual tags may fire and be taught
    LOST       the covariance grew past the lost limits for `lost_s`, or AMCL went
               silent while the AGV kept moving `silent_m`
    MAPPING    a survey is running (slam_toolbox): the pose is shown, never used

The controller treats anything but READY as "map not available": virtual tags do
not fire, real RFID tags act. So this monitor errs towards LOST.

Limitation (first version): it judges AMCL by its own covariance only. The
AMR New Gen stack also checks how well the scan fits the map
(amr-slam: amr_localization localization_monitor); port that next if READY
turns out to be optimistic on the site.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class Limits:
    good_xy_m: float = 0.10
    good_yaw_rad: float = math.radians(5.0)
    lost_xy_m: float = 0.30
    lost_yaw_rad: float = math.radians(15.0)
    confirm_n: int = 5
    lost_s: float = 1.0
    silent_m: float = 3.0


class Health:
    def __init__(self, limits: Limits | None = None, mapping: bool = False) -> None:
        self.lim = limits or Limits()
        self.state = "MAPPING" if mapping else "NO_MAP"
        self.detail = ""
        self._good = 0
        self._bad_since = None
        self._travel_since_update = 0.0

    def seeded(self, why: str) -> None:
        if self.state == "MAPPING":
            return
        self.state, self.detail = "CHECKING", why
        self._good, self._bad_since = 0, None
        self._travel_since_update = 0.0

    def amcl_update(self, t: float, sx: float, sy: float, syaw: float) -> str:
        if self.state in ("MAPPING", "NO_MAP"):
            return self.state
        self._travel_since_update = 0.0
        sxy = max(sx, sy)
        good = sxy <= self.lim.good_xy_m and syaw <= self.lim.good_yaw_rad
        bad = sxy > self.lim.lost_xy_m or syaw > self.lim.lost_yaw_rad
        if good:
            self._bad_since = None
            self._good += 1
            if self.state in ("CHECKING", "LOST") and self._good >= self.lim.confirm_n:
                self.state, self.detail = "READY", f"confirmed over {self._good} updates"
        else:
            self._good = 0
            if self.state == "CHECKING" and bad:
                self.detail = f"not converging (σ {sxy * 1000:.0f} mm, {math.degrees(syaw):.1f}°)"
        if bad and self.state == "READY":
            if self._bad_since is None:
                self._bad_since = t
            elif t - self._bad_since >= self.lim.lost_s:
                self.state = "LOST"
                self.detail = f"σ {sxy * 1000:.0f} mm / {math.degrees(syaw):.1f}° for {self.lim.lost_s:.1f} s"
        elif not bad:
            self._bad_since = None
        return self.state

    def travelled(self, ds_m: float) -> str:
        """Wheel travel since the last AMCL update; AMCL silent while moving = LOST."""
        if self.state == "READY":
            self._travel_since_update += abs(ds_m)
            if self._travel_since_update > self.lim.silent_m:
                self.state = "LOST"
                self.detail = f"no AMCL update over {self._travel_since_update:.1f} m of travel"
        return self.state

    def tf_missing(self, why: str) -> str:
        if self.state in ("READY", "CHECKING"):
            self.state, self.detail = "LOST", why
        return self.state
