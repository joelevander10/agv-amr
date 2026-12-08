"""
drivers/loc_udp.py — link to the map sidecar, and the virtual-tag engine
=======================================================================
Semi-trackless KIM2A: the controller still drives on the tape; the ROS 2 sidecar
(localization/) builds the lidar map and says where the AGV is on it. This task

  * sends the wheel odometry (core/wheel_odom.py, read by the CAN reader) to the
    sidecar at ODOM_HZ, plus operator commands (set / confirm the homepost pose),
  * receives the map pose, keeps state.loc up to date for the HMI,
  * runs the virtual tags (core/virtual_tags.py): it teaches them from real RFID
    reads and fires them as ("map", tag) on state.rfid_queue, where
    rfid_processor.py hands every tag event to LocEngine.on_tag_event().

It is NOT watched by safety_watchdog: losing the map must never stop the AGV on
its tape. With the map lost, virtual tags simply do not fire, and in every mode
a real RFID read then acts (see LocEngine.on_tag_event).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import tempfile
import time
from collections import deque

import config
from core import loc_link
from core.virtual_tags import Arbiter, ShadowStats, TagTable, Trigger, along_lateral
from drivers.base import SensorDriver

logger = logging.getLogger(__name__)

_EXTRAPOLATE_MAX_S = 0.2


class LocEngine:
    """Everything the controller decides about the map. Thread note: called on the
    event loop; the Flask thread only reads summary() and calls the setters,
    which replace whole objects/values (no partial updates seen)."""

    def __init__(self, tags_file: str = None, mode: str = None) -> None:
        self.tags_file = tags_file or config.LOC_TAGS_FILE
        kw = dict(reject_m=config.LOC_TAG_REJECT_M, min_passes_for_reject=config.LOC_TAG_MIN_PASSES)
        self.table = TagTable(**kw)
        if os.path.exists(self.tags_file):
            try:
                with open(self.tags_file) as f:
                    self.table = TagTable.from_json(json.load(f), **kw)
                logger.info("[LOC] %d virtual tag twin(s) loaded from %s (map %r)",
                            len(self.table.all()), self.tags_file, self.table.map_name)
            except Exception as e:  # a broken file must not stop the AGV: start empty, keep the file
                logger.error("[LOC] cannot read %s (%s): starting with no virtual tags", self.tags_file, e)
        self.trigger = Trigger(lateral_m=config.LOC_TAG_LATERAL_M, heading_deg=config.LOC_TAG_HEADING_DEG,
                               lead_m=config.LOC_TAG_LEAD_M, late_m=config.LOC_TAG_LATE_M,
                               min_passes=config.LOC_TAG_MIN_PASSES, max_spread_m=config.LOC_TAG_MAX_SPREAD_M)
        self.arbiter = Arbiter(mode or config.LOC_MODE, config.LOC_DEDUPE_S)
        self.stats = ShadowStats()
        self.teach_enabled = config.LOC_TEACH
        self.events = deque(maxlen=200)
        self.pose = None            # last decoded pose message
        self.pose_rx = None         # monotonic receive time
        self.map_mismatch = False
        self._dirty = False
        self._last_save = 0.0

    # ── map pose ────────────────────────────────────────────────────────────
    def loc_ok(self, now: float) -> bool:
        return (self.pose is not None and self.pose_rx is not None
                and now - self.pose_rx <= config.LOC_POSE_TIMEOUT_S
                and self.pose["state"] == "READY" and not self.map_mismatch)

    def pose_at(self, now: float, v_mps: float):
        """(x, y, yaw) now, extrapolated from the last pose along its heading."""
        p = self.pose
        dt = min(max(0.0, now - self.pose_rx), _EXTRAPOLATE_MAX_S)
        return (p["x"] + v_mps * dt * math.cos(p["yaw"]),
                p["y"] + v_mps * dt * math.sin(p["yaw"]), p["yaw"])

    def on_pose(self, msg: dict, now: float, v_mps: float, moving: bool) -> list:
        self.pose, self.pose_rx = msg, now
        name = msg.get("map", "")
        if name:
            if not self.table.map_name:
                self.table.map_name = name
            mismatch = bool(self.table.all()) and self.table.map_name != name
            if mismatch and not self.map_mismatch:
                logger.warning("[LOC] map is now %r but the virtual tags were taught on %r: "
                               "virtual tags OFF until they are cleared on the LOC page", name, self.table.map_name)
            self.map_mismatch = mismatch
        if not self.loc_ok(now):
            self.trigger.reset()      # re-arm only from behind a twin once the map is trusted again
            return []
        if not moving:
            return []
        return self.trigger.update(self.table, msg["x"], msg["y"], msg["yaw"])

    # ── tag events (from rfid_processor) ────────────────────────────────────
    def on_tag_event(self, source: str, tag: str, now: float, v_mps: float) -> tuple[bool, str]:
        ok = self.loc_ok(now)
        along_mm = None
        twin = None
        if ok:
            x, y, yaw = self.pose_at(now, v_mps)
            twin = self.table.find(tag, yaw)
            if source == "rfid":
                if twin is not None and twin.passes >= 1:
                    along, lat = along_lateral(x, y, twin.x, twin.y, twin.yaw)
                    self.stats.add(tag, along, lat, time.time())
                    along_mm = round(along * 1000)
                if self.teach_enabled and v_mps >= config.LOC_MIN_SPEED_MPS:
                    twin, accepted = self.table.teach(tag, x, y, yaw, time.time())
                    self._dirty = True
                    if not accepted:
                        logger.warning("[LOC] tag %s read %.2f m from its taught spot: not taught (outlier)",
                                       tag, math.hypot(x - twin.x, y - twin.y))
        ready = twin is not None and twin.ready(config.LOC_TAG_MIN_PASSES, config.LOC_TAG_MAX_SPREAD_M)
        act, why = self.arbiter.decide(source, tag, now, has_ready_twin=ready and ok)
        if self.arbiter.mode == "live" and source == "rfid" and act and not ok:
            why += " (map not READY)"
        self.events.append({"t": round(time.time(), 2), "source": source, "tag": tag, "act": act,
                            "why": why, "along_mm": along_mm})
        logger.info("[LOC] %s tag %s -> %s%s", source, tag, "ACT" if act else "log",
                    f" ({why})" + (f", map {along_mm:+d} mm" if along_mm is not None else ""))
        return act, why

    # ── persistence and HMI ─────────────────────────────────────────────────
    def maybe_save(self, now: float, every_s: float = 5.0) -> None:
        if self._dirty and now - self._last_save >= every_s:
            self.save()
            self._last_save = now

    def save(self) -> None:
        d = os.path.dirname(os.path.abspath(self.tags_file))
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(self.table.to_json(), f, indent=1)
        os.replace(tmp, self.tags_file)
        self._dirty = False

    def clear(self, tag: str | None = None) -> int:
        n = self.table.clear(tag)
        if not self.table.all():
            self.table.map_name = self.pose.get("map", "") if self.pose else ""
            self.map_mismatch = False
        self.trigger.reset()
        self.save()
        return n

    def set_mode(self, mode: str) -> None:
        self.arbiter.set_mode(mode)
        logger.info("[LOC] virtual tag mode -> %s", mode)

    def summary(self, now: float) -> dict:
        twins = sorted(self.table.all(), key=lambda t: t.tag)
        stats = {r["tag"]: r for r in self.stats.summary()}
        return {
            "mode": self.arbiter.mode, "teach": self.teach_enabled, "loc_ok": self.loc_ok(now),
            "map": self.table.map_name, "map_mismatch": self.map_mismatch,
            "min_passes": config.LOC_TAG_MIN_PASSES, "max_spread_mm": round(config.LOC_TAG_MAX_SPREAD_M * 1000),
            "twins": [{"tag": t.tag, "x": round(t.x, 3), "y": round(t.y, 3), "yaw_deg": round(math.degrees(t.yaw), 1),
                       "passes": t.passes, "outliers": t.outliers, "spread_mm": round(t.spread_m * 1000),
                       "ready": t.ready(config.LOC_TAG_MIN_PASSES, config.LOC_TAG_MAX_SPREAD_M),
                       "shadow": stats.get(t.tag)} for t in twins],
            "worst_shadow_mm": self.stats.worst_mm(),
            "misses": list(self.trigger.misses)[-10:],
            "events": list(self.events)[-30:],
        }


class _PoseProtocol(asyncio.DatagramProtocol):
    def __init__(self, link: "LocLink", state) -> None:
        self.link, self.state = link, state

    def datagram_received(self, data, addr):
        try:
            msg = loc_link.decode(data)
        except loc_link.LinkError as e:
            self.link.bad += 1
            if self.link.bad % 100 == 1:
                logger.warning("[LOC] bad datagram from %s: %s", addr, e)
            return
        if msg["t"] != "pose":
            return
        self.link.on_pose(self.state, msg)


class LocLink(SensorDriver):
    """Asyncio task: UDP to and from the sidecar, virtual tag firing."""

    def __init__(self) -> None:
        super().__init__("Map sidecar")
        self.bad = 0
        self.seq = 0
        self.engine = None
        self._home_sent = 0.0

    def _speed(self, state, now) -> tuple[float, bool]:
        w = state.wheels
        if w is None or not w.valid(now):
            return 0.0, False
        return w.ground_speed(config.WHEEL_DIAMETER / 2.0), True

    def on_pose(self, state, msg: dict) -> None:
        now = time.monotonic()
        v, ok = self._speed(state, now)
        moving = ok and v >= config.LOC_MIN_SPEED_MPS
        fired = self.engine.on_pose(msg, now, v, moving)
        state.loc = {"link": True, "state": msg["state"], "x": msg["x"], "y": msg["y"], "yaw": msg["yaw"],
                     "sx": msg["sx"], "sy": msg["sy"], "syaw": msg["syaw"], "stamp": msg["stamp"],
                     "rx_t": time.time(), "map": msg["map"], "detail": msg["detail"]}
        for tw in fired:
            state.rfid_queue.put_nowait(("map", tw.tag))
        self._record_rx()

    async def run(self, state) -> None:
        loop = asyncio.get_running_loop()
        self.engine = state.loc_engine or LocEngine()
        state.loc_engine = self.engine
        rx, _ = await loop.create_datagram_endpoint(lambda: _PoseProtocol(self, state),
                                                    local_addr=("127.0.0.1" if config.LOC_SIDECAR_HOST in ("127.0.0.1", "localhost") else "0.0.0.0",
                                                                config.LOC_POSE_PORT))
        tx, _ = await loop.create_datagram_endpoint(asyncio.DatagramProtocol,
                                                    remote_addr=(config.LOC_SIDECAR_HOST, config.LOC_ODOM_PORT))
        logger.info("[LOC] link up: odom -> %s:%d, pose <- :%d, mode %s",
                    config.LOC_SIDECAR_HOST, config.LOC_ODOM_PORT, config.LOC_POSE_PORT, self.engine.arbiter.mode)
        period = 1.0 / config.LOC_ODOM_HZ
        try:
            while True:
                now = time.monotonic()
                w = state.wheels
                if w is not None:
                    (l, r), (vl, vr) = w.angles(), w.speeds()
                    v, ok = self._speed(state, now)
                    self.seq += 1
                    try:
                        tx.sendto(loc_link.odom(self.seq, time.time(), l, r, vl, vr, ok,
                                                state.current_mode or "", v))
                    except OSError:
                        pass
                while state.loc_commands:
                    name = state.loc_commands.pop(0)
                    try:
                        tx.sendto(loc_link.command(name))
                        logger.info("[LOC] command %s sent to the sidecar", name)
                    except (OSError, loc_link.LinkError) as e:
                        logger.warning("[LOC] command %s not sent: %s", name, e)
                if state.homepost_reached_at > self._home_sent:
                    self._home_sent = state.homepost_reached_at
                    try:
                        tx.sendto(loc_link.command("home_reached"))
                    except OSError:
                        pass
                if self.engine.pose_rx is None or now - self.engine.pose_rx > config.LOC_POSE_TIMEOUT_S:
                    if state.loc.get("link"):
                        logger.warning("[LOC] no pose from the sidecar for %.1f s", config.LOC_POSE_TIMEOUT_S)
                    state.loc = {**state.loc, "link": False, "state": "NO_LINK"}
                self.engine.maybe_save(now)
                await asyncio.sleep(period)
        finally:
            rx.close()
            tx.close()
            if self.engine._dirty:
                self.engine.save()
