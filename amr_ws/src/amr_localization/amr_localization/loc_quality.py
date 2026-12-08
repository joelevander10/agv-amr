"""How well the AMR is localised along the stretches it drives (2026-12-07). Pure numpy.

The localization monitor feeds it while localisation is READY: every scan check (the share
of the scan on mapped walls, scan_consistency match_frac) at the robot's map position, at
most once per MOVE_M / MOVE_RAD of travel, plus the corrections the check had to verify
(LOC_CORRECTED) and the losses (LOC_JUMP and the other run-time losses) where they happened.
They are added up per BLOCK_M square of the map and fade with a half-life of HALF_LIFE_S, so
the picture follows the floor as it is lately. One file per map revision,
<state_dir>/loc_quality/<map_id>-rev<N>.npz.

Each block gets a grade the web pages colour along the routes:

  GOOD  the scan fits well (average >= FIT_GOOD, rarely under FIT_CHECK)
  WEAK  the fit is often under FIT_CHECK, the share the check needs to accept a correction,
        or corrections were needed here: a correction here could stop the AMR
  BAD   the fit is poor (average < FIT_BAD or mostly under FIT_CHECK) or the AMR lost its
        position here

spots() groups neighbouring WEAK / BAD blocks into the places worth fixing, worst first.
"""

from __future__ import annotations

import math
import os
import time

import numpy as np

BLOCK_M = 0.50
HALF_LIFE_S = 7 * 86400.0
MOVE_M = 0.25
MOVE_RAD = math.radians(15.0)
FIT_GOOD = 0.75  # = readiness jump_fit_min: a correction is verified at this fit or better
FIT_CHECK = 0.75
FIT_BAD = 0.60  # = readiness min_scan_match: under this the operator could not even confirm
MIN_SAMPLES = 2.0  # (faded) scan checks before a block is graded on its fit
LOW_WEAK, LOW_BAD = 0.2, 0.5  # share of scan checks under FIT_CHECK
MAX_SPOTS = 12
SUBDIR = "loc_quality"
GOOD, WEAK, BAD = 0, 1, 2
NAMES = {GOOD: "good", WEAK: "weak", BAD: "bad"}


def path_for(state_dir: str, map_id: str, revision: int) -> str:
    return os.path.join(state_dir, SUBDIR, f"{map_id}-rev{int(revision)}.npz")


class QualityMap:
    def __init__(self, width: int, height: int, resolution: float, origin_x: float, origin_y: float) -> None:
        self.width, self.height = int(width), int(height)
        self.resolution, self.origin_x, self.origin_y = float(resolution), float(origin_x), float(origin_y)
        self.k = max(1, int(round(BLOCK_M / self.resolution)))  # map cells per block side
        self.bw, self.bh = -(-self.width // self.k), -(-self.height // self.k)
        shape = (self.bh, self.bw)
        self.n = np.zeros(shape, dtype=np.float32)  # scan checks
        self.fit = np.zeros(shape, dtype=np.float32)  # sum of their fit
        self.low = np.zeros(shape, dtype=np.float32)  # of them under FIT_CHECK
        self.corr = np.zeros(shape, dtype=np.float32)  # corrections verified here
        self.loss = np.zeros(shape, dtype=np.float32)  # positions lost here
        self.t_fade = time.time()
        self.samples = 0
        self.updated = 0.0
        self._last: tuple[float, float, float] | None = None
        self.dirty = False

    def same_geometry(
        self, width: int, height: int, resolution: float, origin_x: float, origin_y: float
    ) -> bool:
        return (
            (self.width, self.height) == (int(width), int(height))
            and abs(self.resolution - resolution) < 1e-9
            and abs(self.origin_x - origin_x) < 1e-6
            and abs(self.origin_y - origin_y) < 1e-6
        )

    # ---- counting ----------------------------------------------------------------

    def _block(self, x: float, y: float) -> tuple[int, int] | None:
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        s = self.resolution * self.k
        c = math.floor((x - self.origin_x) / s)
        r = math.floor((y - self.origin_y) / s)
        return (r, c) if 0 <= r < self.bh and 0 <= c < self.bw else None

    def moved_enough(self, pose) -> bool:
        if self._last is None:
            return True
        d = math.hypot(pose[0] - self._last[0], pose[1] - self._last[1])
        a = abs(math.atan2(math.sin(pose[2] - self._last[2]), math.cos(pose[2] - self._last[2])))
        return d >= MOVE_M or a >= MOVE_RAD

    def add_scan(self, pose, fit: float, now: float | None = None) -> bool:
        """One scan check (fit 0..1) with the robot at map `pose` (x, y, yaw). False when skipped
        (not moved enough since the last one, off the map or no number)."""
        if pose is None or not math.isfinite(fit) or not self.moved_enough(pose):
            return False
        b = self._block(pose[0], pose[1])
        if b is None:
            return False
        self._last = tuple(pose)
        self.n[b] += 1.0
        self.fit[b] += float(min(1.0, max(0.0, fit)))
        if fit < FIT_CHECK:
            self.low[b] += 1.0
        self.samples += 1
        self._touch(now)
        return True

    def add_event(self, pose, kind: str, now: float | None = None) -> bool:
        """A correction the check verified ("corrected") or a position lost ("lost") at `pose`."""
        if pose is None or kind not in ("corrected", "lost"):
            return False
        b = self._block(pose[0], pose[1])
        if b is None:
            return False
        (self.corr if kind == "corrected" else self.loss)[b] += 1.0
        self._touch(now)
        return True

    def _touch(self, now: float | None) -> None:
        self.updated = time.time() if now is None else now
        self.dirty = True

    def fade(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        dt = now - self.t_fade
        if dt <= 0:
            return
        f = np.float32(0.5 ** (dt / HALF_LIFE_S))
        for arr in (self.n, self.fit, self.low, self.corr, self.loss):
            arr *= f
        self.t_fade = now

    # ---- reading -------------------------------------------------------------------

    def grades(self) -> np.ndarray:
        """GOOD / WEAK / BAD per block; -1 where nothing was recorded."""
        n = self.n
        avg = np.divide(self.fit, n, out=np.zeros_like(n), where=n > 0)
        low = np.divide(self.low, n, out=np.zeros_like(n), where=n > 0)
        enough = n >= MIN_SAMPLES
        g = np.full(n.shape, -1, dtype=np.int8)
        seen = enough | (self.corr >= 0.5) | (self.loss >= 0.5)
        g[seen] = GOOD
        weak = (enough & ((avg < FIT_GOOD) | (low >= LOW_WEAK))) | (self.corr >= 0.5)
        bad = (enough & ((avg < FIT_BAD) | (low >= LOW_BAD))) | (self.loss >= 0.5)
        g[weak] = WEAK
        g[bad] = BAD
        return g

    def _centre(self, br, bc):
        s = self.resolution * self.k
        return self.origin_x + (bc + 0.5) * s, self.origin_y + (br + 0.5) * s

    def blocks(self) -> list[list[float]]:
        """[[x, y, grade, avg_fit, low_share, corrections, losses, checks], ...] of every graded
        block (its centre in map metres)."""
        g = self.grades()
        br, bc = np.nonzero(g >= 0)
        if br.size == 0:
            return []
        cx, cy = self._centre(br, bc)
        n = self.n[br, bc]
        avg = np.where(n > 0, self.fit[br, bc] / np.maximum(n, 1e-6), 0.0)
        low = np.where(n > 0, self.low[br, bc] / np.maximum(n, 1e-6), 0.0)
        return [
            [
                round(float(a), 3),
                round(float(b), 3),
                int(gr),
                round(float(f), 2),
                round(float(lo), 2),
                round(float(co), 1),
                round(float(lo2), 1),
                round(float(nn), 1),
            ]
            for a, b, gr, f, lo, co, lo2, nn in zip(
                cx, cy, g[br, bc], avg, low, self.corr[br, bc], self.loss[br, bc], n, strict=True
            )
        ]

    def spots(self, limit: int = MAX_SPOTS) -> list[dict]:
        """Neighbouring WEAK / BAD blocks grouped into places worth fixing, worst first: box,
        grade, average fit, corrections, losses and what to do."""
        g = self.grades()
        sig = g >= WEAK
        if not sig.any():
            return []
        seen = np.zeros_like(sig)
        out = []
        for r0, c0 in zip(*np.nonzero(sig), strict=True):
            if seen[r0, c0]:
                continue
            stack, cells = [(r0, c0)], []
            seen[r0, c0] = True
            while stack:
                r, c = stack.pop()
                cells.append((r, c))
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        rr, cc = r + dr, c + dc
                        if 0 <= rr < self.bh and 0 <= cc < self.bw and sig[rr, cc] and not seen[rr, cc]:
                            seen[rr, cc] = True
                            stack.append((rr, cc))
            rs = np.array([p[0] for p in cells])
            cs = np.array([p[1] for p in cells])
            n = float(self.n[rs, cs].sum())
            fit = float(self.fit[rs, cs].sum()) / n if n > 0 else None
            low = float(self.low[rs, cs].sum()) / n if n > 0 else None
            corr, loss = float(self.corr[rs, cs].sum()), float(self.loss[rs, cs].sum())
            worst = int(g[rs, cs].max())
            s = self.resolution * self.k
            box = [
                self.origin_x + cs.min() * s,
                self.origin_y + rs.min() * s,
                self.origin_x + (cs.max() + 1) * s,
                self.origin_y + (rs.max() + 1) * s,
            ]
            out.append(
                {
                    "box": [round(v, 2) for v in box],
                    "grade": NAMES[worst],
                    "fit": None if fit is None else round(fit, 2),
                    "low_share": None if low is None else round(low, 2),
                    "corrections": round(corr, 1),
                    "losses": round(loss, 1),
                    "blocks": len(cells),
                    "advice": advice(worst, fit, corr, loss),
                    "_score": worst * 1000 + loss * 100 + corr * 10 + (1.0 - (1.0 if fit is None else fit)),
                }
            )
        out.sort(key=lambda d: -d["_score"])
        for d in out:
            d.pop("_score")
        return out[:limit]

    # ---- files ---------------------------------------------------------------------

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            np.savez_compressed(
                fh,
                n=self.n,
                fit=self.fit,
                low=self.low,
                corr=self.corr,
                loss=self.loss,
                meta=np.array(
                    [
                        self.width,
                        self.height,
                        self.resolution,
                        self.origin_x,
                        self.origin_y,
                        self.t_fade,
                        self.samples,
                        self.updated,
                    ],
                    dtype=np.float64,
                ),
            )
        os.replace(tmp, path)
        self.dirty = False


def advice(grade: int, fit: float | None, corr: float, loss: float) -> str:
    what = []
    if loss >= 0.5:
        what.append("the AMR lost its position here")
    elif corr >= 0.5:
        what.append("AMCL had to correct the position here")
    if fit is not None:
        what.append(f"{100 * fit:.0f} % of the scan on mapped walls on average")
    head = "; ".join(what) or "few checks yet"
    return (
        f"{head}. Edit areas: Show on map in Alarms → Localisation losses tells why. Objects that "
        "come and go: Dynamic area; a lasting change: Re-map area; still faulting: a Tolerance "
        "zone over it, and a slow zone through it on the route"
        if grade == BAD
        else f"{head}. Watch it; a Dynamic area over moving objects there, or a Tolerance zone "
        "if a correction ever stops the AMR here"
    )


def load(path: str) -> QualityMap | None:
    """The saved counts (faded to now), or None when there are none or they are unreadable."""
    try:
        with np.load(path) as z:
            m = z["meta"]
            q = QualityMap(int(m[0]), int(m[1]), float(m[2]), float(m[3]), float(m[4]))
            if z["n"].shape != q.n.shape:
                return None
            q.n, q.fit, q.low, q.corr, q.loss = (
                z[k].astype(np.float32) for k in ("n", "fit", "low", "corr", "loss")
            )
            q.t_fade, q.samples, q.updated = float(m[5]), int(m[6]), float(m[7])
    except (OSError, KeyError, ValueError, IndexError):
        return None
    q.fade()
    return q
