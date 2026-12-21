"""Where things are on the Goodyear layout drawing: points along a route, the zones as lines, the labels.

Used by the virtual AGVs (fleet/virtual_agv.py) to report agvPosition and by the station page to draw the
map. Coordinates are the layout pixels of fleet/goodyear.py POINTS; positions sent over VDA 5050 are in
metres in the frame LAYOUT_MAP_ID: x = px * MPP, y = -py * MPP (y up, like a ROS map).

A real AGV reports positions in its own SLAM map, which is not this frame: the station draws an AGV only
when its agvPosition.mapId is LAYOUT_MAP_ID (until a transform from the site map is set up).
"""

from __future__ import annotations

import math
from functools import cache, lru_cache

from fleet import goodyear as gy

LAYOUT_MAP_ID = "goodyear-layout"


def _poly_at(pts, d_px):
    for a, b in zip(pts, pts[1:], strict=False):
        seg = math.dist(a, b)
        if d_px <= seg or b is pts[-1]:
            t = 0.0 if seg == 0 else min(max(d_px / seg, 0.0), 1.0)
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        d_px -= seg
    return tuple(pts[-1])


@cache
def _groups(route_name):
    r = gy.home_route() if route_name == "home" else gy.route(route_name)
    out = []
    for sp in r.spans:
        e = sp.id.split("#")[0]
        if out and out[-1][0] == e:
            out[-1][2] = sp.s1
        else:
            out.append([e, sp.s0, sp.s1])
    return out


def point(route_name, s):
    """Layout pixel (x, y) at s metres along a route ("home" for the HOME slots, else a line)."""
    g = _groups(route_name)
    for k, (e, a, b) in enumerate(g):
        if s <= b + 1e-9 or k == len(g) - 1:
            if e == gy.CROSSING:
                p0 = gy.POINTS[g[k - 1][0]][-1]
                p1 = gy.POINTS[g[k + 1][0]][0]
                t = min(max((s - a) / (b - a), 0.0), 1.0)
                return (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
            return _poly_at(gy.POINTS[e], max(0.0, s - a) * (gy.length_m(e) / (b - a)) / gy.MPP)
    return (0.0, 0.0)


def pose(route_name, s):
    """(x m, y m, theta rad) in LAYOUT_MAP_ID at s along a route."""
    x0, y0 = point(route_name, max(0.0, s - 0.3))
    x1, y1 = point(route_name, s + 0.3)
    px, py = point(route_name, s)
    return px * gy.MPP, -py * gy.MPP, math.atan2(-(y1 - y0), x1 - x0)


@lru_cache(maxsize=1)
def layout():
    """Everything the station page needs to draw the map, in layout pixels."""
    zones = []
    kinds = gy.vda_zones()
    for z in kinds:
        for line in gy.LINES:
            c = next((c for c in gy.crossings(line) if c["zone"] == z), None)
            if c:
                k = max(2, int((c["S_out"] - c["S_in"]) / 0.5) + 1)
                pts = [point(line, c["S_in"] + (c["S_out"] - c["S_in"]) * i / k) for i in range(k + 1)]
                zones.append({"id": z, "kind": kinds[z], "pts": [[round(x, 1), round(y, 1)] for x, y in pts]})
                break
    marks = []
    for line in gy.LINES:
        s = next(p for p, lab in gy.route(line).stops if lab.startswith("swap"))
        x, y = point(line, s)
        dock_edge = gy.DOCKS[line][0]
        marks.append(
            {"label": line, "xy": [round(x, 1), round(y, 1)], "on_lane": dock_edge not in gy.BRANCHES}
        )
    s = next(p for p, lab in gy.route("VMI1").stops if lab == "paint drop")
    marks.append({"label": "Paint drop", "xy": [round(v, 1) for v in point("VMI1", s)], "on_lane": False})
    marks.append(
        {
            "label": "HOME",
            "xy": [round(v, 1) for v in point("home", gy.home_route().length)],
            "on_lane": False,
        }
    )
    return {
        "map_id": LAYOUT_MAP_ID,
        "mpp": gy.MPP,
        "edges": {e: [list(p) for p in pts] for e, pts in gy.POINTS.items()},
        "zones": zones,
        "marks": marks,
        "train_m": gy.TRAIN,
        "bare_m": gy.BARE,
    }


def lane_docks():
    """Lines whose dock is on a lane, not in a pull-in: an AGV waiting there blocks the lane."""
    return [line for line, (edge, _f) in gy.DOCKS.items() if edge not in gy.BRANCHES]
