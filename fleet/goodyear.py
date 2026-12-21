"""Goodyear site (i-Prime proposal, 3 AGVs, 10 lines): the route graph for the traffic manager.

Geometry was traced from the proposal layout (slide 6, 1434 x 1298 px) on 2026-12-04 and scaled
at MPP = 0.064 m/px. That scale reproduces the proposal's VMI loop (226.9 m) and a 3.45 m trolley
on the drawing. Replace POINTS with coordinates taken from the site map once it is mapped: the
section ids, routes and zones do not depend on the numbers.

Flow is one-way everywhere. Home is three slots at the supermarket (2); every job starts at the
front slot (hook the empty lorry), drives to its line (swap lorries), drops the full lorry at the
paint branch (5) and parks at the back of the home queue.
"""

from __future__ import annotations

import math

from fleet.traffic import Route, Section, Zone, split

MPP = 0.064
MAIN_BLOCK = 6.0  # metres; a towed train is 5.3 m
HOME_BLOCK = 2.0  # home slots: AGVs there carry no trolley (1.6 m)
BRANCH_BLOCK = 3.0
TRAIN = 5.3  # AGV 1.53 m + hitch + 3.45 m trolley
BARE = 1.6

# Edges: polylines in layout pixels. Branch edges (station pull-ins) are marked in BRANCHES.
POINTS = {
    "home_down": [(979, 255), (979, 400)],
    "down_a": [(979, 400), (979, 548)],
    "down_b": [(979, 548), (979, 720)],
    "down_c": [(979, 720), (979, 770), (970, 795), (945, 806), (880, 808), (864, 822), (860, 985)],
    "short": [(860, 985), (850, 1003), (840, 1006), (587, 1007)],
    "bot_a": [(860, 985), (860, 1105), (845, 1117), (790, 1117)],
    "bot_b": [(790, 1117), (707, 1117)],
    "bot_c": [(707, 1117), (593, 1117)],
    "bot_d": [(593, 1117), (510, 1117)],
    "bot_e": [(510, 1117), (413, 1117)],
    "bot_f": [(413, 1117), (330, 1117)],
    "bot_g": [(330, 1117), (262, 1117)],
    "bot_h": [(262, 1117), (225, 1112), (205, 1095), (203, 1030), (212, 1012)],
    "bot_i": [(212, 1012), (228, 1008), (587, 1007)],
    "corr_a": [(587, 1007), (585, 885)],
    "corr_b": [(585, 885), (585, 800)],
    "corr_c": [(585, 800), (598, 778), (925, 775), (948, 760), (957, 735), (957, 550)],
    "up_a": [(957, 512), (957, 390)],
    "up_b": [(957, 390), (957, 292)],
    "up_c": [(957, 292), (957, 237)],
    "up_d": [(957, 237), (957, 180), (967, 166), (980, 165)],
    "h12": [(980, 165), (1004, 165)],
    "h23": [(1004, 165), (1017, 172), (1017, 190), (1008, 197), (988, 197), (979, 207), (979, 255)],
    "spur_a": [(957, 550), (475, 550), (463, 540), (465, 530), (475, 522), (500, 522)],
    "spur_b": [(500, 522), (600, 522)],
    "spur_c": [(600, 522), (948, 522), (957, 512)],
    "br_paint": [(957, 292), (905, 292), (898, 282), (898, 265), (898, 247), (905, 238), (957, 237)],
    "br_v5": [(585, 885), (575, 875), (575, 840), (575, 810), (585, 800)],
    "br_v1": [(790, 1117), (773, 1133), (748, 1133), (723, 1133), (707, 1117)],
    "br_v2": [(593, 1117), (577, 1133), (550, 1133), (523, 1133), (510, 1117)],
    "br_v3": [(413, 1117), (396, 1133), (371, 1133), (347, 1133), (330, 1117)],
    "br_v4": [
        (262, 1117),
        (245, 1133),
        (220, 1132),
        (195, 1131),
        (183, 1110),
        (183, 1060),
        (190, 1025),
        (212, 1012),
    ],
}
BRANCHES = {"br_paint", "br_v1", "br_v2", "br_v3", "br_v4", "br_v5"}
HOME = {"up_d", "h12", "h23"}
# The spur entry crosses the up lane at (957, 550): one shared section for both directions.
CROSSING = "XJ1"
CROSSING_LEN = 2.4


def length_m(edge: str) -> float:
    p = POINTS[edge]
    return sum(math.dist(a, b) for a, b in zip(p, p[1:], strict=False)) * MPP


def sections(edge: str) -> list[Section]:
    if edge == CROSSING:
        return [Section(CROSSING, CROSSING_LEN)]
    block = HOME_BLOCK if edge in HOME else BRANCH_BLOCK if edge in BRANCHES else MAIN_BLOCK
    return split(edge, length_m(edge), block, branch=edge in BRANCHES)


_DOWN = ["home_down", "down_a"]
_TO_VMI = _DOWN + ["down_b", "down_c"]
_RETURN = ["corr_c", CROSSING, "up_a", "up_b", "br_paint", "up_d", "h12", "h23"]
_SPUR = _DOWN + [CROSSING, "spur_a", "spur_b", "spur_c", "up_a", "up_b", "br_paint", "up_d", "h12", "h23"]


def _vmi(n: int) -> list[str]:
    bottom = ["bot_a", "bot_b", "bot_c", "bot_d", "bot_e", "bot_f", "bot_g", "bot_h", "bot_i"]
    skip = {1: "bot_b", 2: "bot_d", 3: "bot_f", 4: "bot_h"}[n]
    return _TO_VMI + [f"br_v{n}" if e == skip else e for e in bottom] + ["corr_a", "corr_b"] + _RETURN


EDGES = {
    "VMI1": _vmi(1),
    "VMI2": _vmi(2),
    "VMI3": _vmi(3),
    "VMI4": _vmi(4),
    "VMI5": _TO_VMI + ["short", "corr_a", "br_v5"] + _RETURN,
    "B1": _TO_VMI + ["short", "corr_a", "corr_b"] + _RETURN,
    "B3": _SPUR,
    "B4": _SPUR,
    "B2": _SPUR,
    "F2.5": _SPUR,
}
# Where the AGV stops to swap lorries: (edge, fraction of the edge). On a branch the stop is pushed
# far enough in that the whole train is off the main line (see dock_position).
DOCKS = {
    "VMI1": ("br_v1", 0.5),
    "VMI2": ("br_v2", 0.5),
    "VMI3": ("br_v3", 0.5),
    "VMI4": ("br_v4", 0.3),
    "VMI5": ("br_v5", 0.5),
    "B1": ("down_b", 1.0),
    "B3": ("home_down", 1.0),
    "B4": ("up_a", 1.0),
    "B2": ("spur_c", 0.0),
    "F2.5": ("spur_a", 1.0),
}
PAINT_DOCK = ("br_paint", 0.5)
# Calls: C/T s per tyre and loops per day at 12 tyres per lorry (proposal slide 2).
LINES = {
    "VMI1": (67, 76.42),
    "VMI2": (66, 76.42),
    "VMI3": (67, 76.42),
    "VMI4": (65, 76.42),
    "VMI5": (69, 76.42),
    "B1": (97.8, 45.08),
    "B3": (97.8, 45.08),
    "B4": (97.8, 45.08),
    "B2": (97.8, 45.08),
    "F2.5": (360, 12.88),
}


def _edge_starts(edges: list[str]) -> dict[str, float]:
    out, s = {}, 0.0
    for e in edges:
        out[e] = s
        s += sum(x.length for x in sections(e))
    return out


def dock_position(
    edges: list[str], edge: str, frac: float, train: float = TRAIN, margin: float = 0.4
) -> float:
    start = _edge_starts(edges)[edge]
    length = sum(x.length for x in sections(edge))
    s = start + frac * length
    if edge in BRANCHES:
        s = max(s, start + train + margin)  # the whole train inside the pull-in
        s = min(s, start + length - 0.1)
    return s


def route(line: str, train: float = TRAIN) -> Route:
    edges = EDGES[line]
    secs = [x for e in edges for x in sections(e)]
    stops = [
        (0.0, "hook"),
        (dock_position(edges, *DOCKS[line], train=train), f"swap {line}"),
        (dock_position(edges, *PAINT_DOCK, train=train), "paint drop"),
    ]
    return Route(line, secs, stops)


def home_route() -> Route:
    """The three home slots, used to place AGVs at start-up."""
    return Route("home", [x for e in ("up_d", "h12", "h23") for x in sections(e)])


def zones() -> list[Zone]:
    """Station branches (one AGV each), the spur crossing, and every merge, found from the routes."""
    out = [Zone(e, frozenset(x.id for x in sections(e)), clear_after=False) for e in sorted(BRANCHES)]
    out.append(Zone("spur crossing", frozenset({CROSSING}), clear_after=True))
    taken = {sid for z in out for sid in z.sections}
    preds: dict[str, set] = {}
    for line in EDGES:
        ids = [sp.id for sp in route(line).spans]
        for a, b in zip(ids, ids[1:], strict=False):
            preds.setdefault(b, set()).add(a)
    for sid in sorted(preds):
        if len(preds[sid]) > 1 and sid not in taken:
            out.append(Zone(f"merge {sid}", frozenset({sid}), clear_after=True))
    return out


def pull_in_report(train: float = TRAIN, margin: float = 0.4) -> list[tuple[str, float, bool]]:
    """(branch, usable length m, long enough for the whole train)."""
    return [(e, length_m(e), length_m(e) >= train + margin + 0.1) for e in sorted(BRANCHES)]


# --------------------------------------------------------------------------------------------------
# VDA 5050 RELEASE zones (contract v1.6 section 13, generalised): what the main station arbitrates.
# The polygons are drawn on each AGV's own map with these ids; the station only knows the ids.
ZONE_SET_ID = "GOODYEAR-TRAFFIC-1"
BRANCH_ZONE, MERGE_ZONE, CROSSING_ZONE = "branch", "merge", "crossing"
HOME_NODE, PAINT_NODE = "HOME", "PAINT"


def dock_node(line: str) -> str:
    return "DOCK-" + line.replace(".", "_")


def vda_zone_id(zone: Zone) -> str:
    """A zoneId the AGV's requestId pattern accepts ([A-Za-z0-9_-]): BR-V1, BR-PAINT, XJ1, M-BOT_C."""
    if zone.name in BRANCHES:
        return "BR-" + zone.name[3:].upper()
    if zone.name == "spur crossing":
        return CROSSING
    return "M-" + zone.name.split(" ", 1)[1].split("#")[0].upper()


def vda_zones() -> dict[str, str]:
    """{zoneId: kind} for the station."""
    out = {}
    for z in zones():
        if z.name in BRANCHES:
            kind = BRANCH_ZONE
        else:
            kind = CROSSING_ZONE if z.name == "spur crossing" else MERGE_ZONE
        out[vda_zone_id(z)] = kind
    return out


def crossings(line: str, train: float = TRAIN) -> list[dict]:
    """The zones a job for `line` passes, in route order:
    [{"zone", "kind", "approach", "S_in", "S_out", "after_stop"}]. approach is "branch" when the section
    before the zone is a station branch (the AGV is leaving a pull-in), else "main". after_stop is how
    many of the job's stops (hook, swap, paint drop) lie at or before S_in: the station matches it with
    the AGV's last node to know which crossing a request is for."""
    r = route(line, train)
    by_section = {sid: z for z in zones() for sid in z.sections}
    kinds = vda_zones()
    out, cur = [], None
    for k, sp in enumerate(r.spans):
        z = by_section.get(sp.id)
        if z is not None and cur is not None and cur["zone"] == vda_zone_id(z):
            cur["S_out"] = sp.s1
            continue
        if z is None:
            cur = None
            continue
        zid = vda_zone_id(z)
        prev = r.spans[k - 1] if k else None
        cur = {
            "zone": zid,
            "kind": kinds[zid],
            "approach": "branch"
            if prev is not None and prev.branch and kinds[zid] != BRANCH_ZONE
            else "main",
            "S_in": sp.s0,
            "S_out": sp.s1,
            "after_stop": sum(1 for p, _ in r.stops if p <= sp.s0 + 1e-6),
        }
        out.append(cur)
    return out


def approach(line: str, last_stop: int, zone_id: str) -> str:
    """Which way a job for `line` that has passed `last_stop` stops (0 = hook at HOME) comes into zone_id:
    the first crossing of that zone at or after its last stop."""
    for c in crossings(line):
        if c["zone"] == zone_id and c["after_stop"] >= last_stop:
            return c["approach"]
    return "main"


def order_id(line: str, utc_stamp: str) -> str:
    """The station's orderId for a job: '<line>-<UTC yyyymmddThhmmss>' (unique, readable, '.' -> '_')."""
    return f"{line.replace('.', '_')}-{utc_stamp}"


def line_of_order(order_id_: str) -> str | None:
    """The line an orderId made by order_id() serves, or None."""
    head = (order_id_ or "").rsplit("-", 1)[0]
    for line in LINES:
        if head == line.replace(".", "_"):
            return line
    return None


def last_stop(line: str, last_node: str) -> int:
    """How many of a job's stops are done, from the AGV's lastNodeId (crossings()' after_stop)."""
    return {HOME_NODE: 1, dock_node(line): 2, PAINT_NODE: 3}.get(last_node, 1)
