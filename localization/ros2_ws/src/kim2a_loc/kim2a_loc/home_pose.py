"""The homepost's pose on each map: saved by the operator, used to (re)seed AMCL. Pure file I/O.

File: <maps_dir>/home_poses.json  {"<map name>": {"x": .., "y": .., "yaw": .., "saved": "<iso time>"}}
"""

from __future__ import annotations

import datetime
import json
import math
import os
import tempfile


def load(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        doc = json.load(f)
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: not an object")
    return doc


def get(path: str, map_name: str):
    p = load(path).get(map_name)
    if not p:
        return None
    x, y, yaw = float(p["x"]), float(p["y"]), float(p["yaw"])
    if not all(math.isfinite(v) for v in (x, y, yaw)):
        raise ValueError(f"{path}: {map_name} has a non-finite pose")
    return x, y, yaw


def save(path: str, map_name: str, x: float, y: float, yaw: float) -> None:
    doc = load(path)
    doc[map_name] = {"x": round(x, 4), "y": round(y, 4), "yaw": round(yaw, 5),
                     "saved": datetime.datetime.now().isoformat(timespec="seconds")}
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
