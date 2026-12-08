"""
core/loc_link.py — message format between the KIM2A controller and the map sidecar
==================================================================================
The controller keeps driving on tape. A ROS 2 sidecar (localization/) builds the
lidar map and localises on it. They talk over UDP on the AGV PC, one JSON object
per datagram, so either side can be restarted without the other noticing more
than a short gap, and a datagram can be read with `nc -ul`.

    controller -> sidecar   (ODOM_PORT, ~50 Hz)
        {"t": "odom", "seq": n, "stamp": s, "l": rad, "r": rad, "vl": rad/s,
         "vr": rad/s, "ok": bool, "mode": "running", "spd": m/s}
    controller -> sidecar   (ODOM_PORT, on demand)
        {"t": "cmd", "name": "set_home" | "at_home" | "home_reached"}
    sidecar -> controller   (POSE_PORT, ~20 Hz)
        {"t": "pose", "stamp": s, "x": m, "y": m, "yaw": rad, "sx": m, "sy": m,
         "syaw": rad, "state": "READY" | "CHECKING" | "LOST" | "NO_MAP" | "MAPPING",
         "map": "kim2a rev 3", "detail": ""}

Pure: no sockets, no clock. The sidecar keeps an identical copy of this file
(localization/ros2_ws/src/kim2a_loc/kim2a_loc/loc_link.py); a test checks they
stay the same.
"""

from __future__ import annotations

import json
import math

VERSION = 1
LOC_STATES = ("READY", "CHECKING", "LOST", "NO_MAP", "MAPPING")
COMMANDS = ("set_home", "at_home", "home_reached")
MAX_DATAGRAM = 1400


class LinkError(ValueError):
    """A datagram that is not a valid message. The receiver drops it."""


def _finite(v, name):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise LinkError(f"{name}: not a number ({v!r})") from None
    if not math.isfinite(f):
        raise LinkError(f"{name}: not finite ({v!r})")
    return f


def encode(msg: dict) -> bytes:
    data = json.dumps({"v": VERSION, **msg}, separators=(",", ":")).encode()
    if len(data) > MAX_DATAGRAM:
        raise LinkError(f"message too long ({len(data)} bytes)")
    return data


def odom(seq: int, stamp: float, left_rad: float, right_rad: float,
         left_rad_s: float, right_rad_s: float, ok: bool, mode: str = "", v_mps: float = 0.0) -> bytes:
    return encode({"t": "odom", "seq": int(seq), "stamp": float(stamp),
                   "l": float(left_rad), "r": float(right_rad),
                   "vl": float(left_rad_s), "vr": float(right_rad_s),
                   "ok": bool(ok), "mode": str(mode), "spd": float(v_mps)})


def command(name: str) -> bytes:
    if name not in COMMANDS:
        raise LinkError(f"unknown command {name!r}")
    return encode({"t": "cmd", "name": name})


def pose(stamp: float, x: float, y: float, yaw: float, sx: float, sy: float, syaw: float,
         state: str, map_name: str = "", detail: str = "") -> bytes:
    if state not in LOC_STATES:
        raise LinkError(f"unknown state {state!r}")
    return encode({"t": "pose", "stamp": float(stamp), "x": float(x), "y": float(y),
                   "yaw": float(yaw), "sx": float(sx), "sy": float(sy), "syaw": float(syaw),
                   "state": state, "map": str(map_name), "detail": str(detail)[:200]})


def decode(data: bytes) -> dict:
    """Bytes -> a checked dict. Raises LinkError for anything malformed."""
    try:
        msg = json.loads(data.decode())
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise LinkError(f"not JSON: {e}") from None
    if not isinstance(msg, dict):
        raise LinkError("not an object")
    if msg.get("v") != VERSION:
        raise LinkError(f"version {msg.get('v')!r} != {VERSION}")
    kind = msg.get("t")
    if kind == "odom":
        for k in ("stamp", "l", "r", "vl", "vr", "spd"):
            msg[k] = _finite(msg.get(k), k)
        msg["seq"] = int(msg.get("seq", 0))
        msg["ok"] = bool(msg.get("ok", False))
        msg["mode"] = str(msg.get("mode", ""))
    elif kind == "pose":
        for k in ("stamp", "x", "y", "yaw", "sx", "sy", "syaw"):
            msg[k] = _finite(msg.get(k), k)
        if msg.get("state") not in LOC_STATES:
            raise LinkError(f"unknown state {msg.get('state')!r}")
        msg["map"] = str(msg.get("map", ""))
        msg["detail"] = str(msg.get("detail", ""))
    elif kind == "cmd":
        if msg.get("name") not in COMMANDS:
            raise LinkError(f"unknown command {msg.get('name')!r}")
    else:
        raise LinkError(f"unknown type {kind!r}")
    return msg
