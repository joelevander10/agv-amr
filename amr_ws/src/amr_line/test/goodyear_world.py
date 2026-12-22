"""The Goodyear site for the closed-loop tests: missions/goodyear.json with a graph and RELEASE zones made
from the proposal drawing (fleet/goodyear.py), the real FollowJob, the real bridge decisions
(amr_station.bridge_core) and the real main station (fleet.station) wired together without a socket.

Not real: the wheels (they do what is commanded), the locator (S is the wheel travel) and other AGVs in the
way (the scanner's job). A taught station is the AGV's centre, FRONT_M behind the front the drawing marks."""
import json
import math
import pathlib
import sys

_SRC = pathlib.Path(__file__).resolve().parents[2]
for _d in (str(_SRC / "amr_station"), str(_SRC.parents[1])):     # the bridge; the repo root (fleet)
    if _d not in sys.path:
        sys.path.append(_d)

from agv_core import mission as missions  # noqa: E402
from calling_world import SETTLE, CallingWorld  # noqa: E402
from fleet import goodyear as gy  # noqa: E402
from fleet.station import Station  # noqa: E402
from test_mission_engine import CENTRED  # noqa: E402
from test_site_run import FORK, FORK_NEG  # noqa: E402

from amr_line import job as lj  # noqa: E402
from amr_line import tape_graph as tg  # noqa: E402
from amr_line import tape_teach as tt  # noqa: E402
from amr_line import trip_route as trr  # noqa: E402
from amr_line import zones as zmod  # noqa: E402
from amr_station import bridge_core, vda_state  # noqa: E402

FRONT_M = 0.6
FORK_BACK_M = 0.4
# The junctions on the drawing, in its pixels.
AT = {
    "J-SPUR": (979, 548), "X-SPUR": (957, 550), "X-UP": (957, 550), "J-SHORT": (860, 985),
    "J-V1A": (790, 1117), "J-V1B": (707, 1117), "J-V2A": (593, 1117), "J-V2B": (510, 1117),
    "J-V3A": (413, 1117), "J-V3B": (330, 1117), "J-V4A": (262, 1117), "J-V4B": (212, 1012),
    "J-CORR": (587, 1007), "J-V5A": (585, 885), "J-V5B": (585, 800), "J-UP": (957, 512),
    "J-PA": (957, 292), "J-PB": (957, 237),
}
CROSS = {"tracks": [{"index": 1, "pos_mm": -45, "width": 10}, {"index": 2, "pos_mm": 0, "width": 10},
                    {"index": 3, "pos_mm": 45, "width": 10}], "has_track": True, "nlcp": 7, "track_level": 5}


def metres(p):
    return p[0] * gy.MPP, -p[1] * gy.MPP            # the drawing's y points down


def polyline(line):
    """The line's whole route on the drawing, from HOME back to HOME, no point twice in a row."""
    pts = []
    for edge in gy.EDGES[line]:
        for p in ([AT["X-UP"]] if edge == gy.CROSSING else gy.POINTS[edge]):
            if not pts or pts[-1] != p:
                pts.append(p)
    return pts


def along(edge, d):
    """(x, y, heading) in metres, d metres into an edge of the drawing."""
    pts = [metres(p) for p in gy.POINTS[edge]]
    for a, b in zip(pts, pts[1:], strict=False):
        n = math.dist(a, b)
        if d <= n or b == pts[-1]:
            h = math.atan2(b[1] - a[1], b[0] - a[0])
            return a[0] + d * math.cos(h), a[1] + d * math.sin(h), h
        d -= n
    raise AssertionError(edge)


def line_of(circuit):
    group = next(g for g in SITE["GROUPS"].values() if g["circuit"] == circuit)
    return next(iter(group["machines"]))


SITE = missions.load_site("goodyear")


def docks():
    """{station: (edge, metres into it)} of the front of a parked AGV."""
    out = {}
    for line, (edge, frac) in {**gy.DOCKS, "PAINT": gy.PAINT_DOCK}.items():
        edges = gy.EDGES["VMI1" if line == "PAINT" else line]
        d = gy.dock_position(edges, edge, frac) - gy._edge_starts(edges)[edge]
        out["PAINT" if line == "PAINT" else gy.dock_node(line)] = (edge, d)
    return out


def graph(site=SITE):
    legs = {}
    for cid, c in site["CIRCUITS"].items():
        pts = polyline(line_of(cid))
        cuts = [pts.index(AT[leg["from"]]) for leg in c["legs"]]     # home leg last
        assert cuts == sorted(cuts), cid
        for leg, a, b in zip(c["legs"], cuts, [*cuts[1:], None], strict=True):
            run = pts[a:] + pts[:cuts[0] + 1] if b is None else pts[a:b + 1]
            xy = [metres(p) for k, p in enumerate(run) if not k or p != run[k - 1]]
            legs.setdefault(leg["id"], tg.Leg(leg["id"], leg["from"], leg["order"], leg["to"],
                                              tg.resample(xy), end_kind="fork", fork_back_m=FORK_BACK_M))
    g = tg.Graph({"map_id": "gy", "map_revision": 1, "map_sha256": "ab" * 32}, list(legs.values()))
    for sid, (edge, d) in {**docks(), "HOME": ("home_down", 0.0)}.items():
        x, y, h = along(edge, d)
        centre = (x - FRONT_M * math.cos(h), y - FRONT_M * math.sin(h), h)
        g.put_station(tt.project_station(g, site, sid, centre))
    return g


def zone_polygons(width=0.2, inset=0.6):
    """Each zone of the station as a strip along its tape. A branch strip starts `inset` in, so the main line
    beside its two forks is outside it: whoever draws them on the map must do the same."""
    out = {}
    for z in gy.zones():
        edge = z.name if z.name in gy.BRANCHES else None
        if edge:
            lo, hi = inset, gy.length_m(edge) - inset
        elif z.name == "spur crossing":
            x, y = metres(AT["X-UP"])
            out[gy.vda_zone_id(z)] = [(x - 0.5, y - 0.5), (x + 0.5, y - 0.5), (x + 0.5, y + 0.5),
                                      (x - 0.5, y + 0.5)]
            continue
        else:
            sid, = z.sections
            edge = sid.split("#")[0]
            s = 0.0
            for sec in gy.sections(edge):
                if sec.id == sid:
                    lo, hi = s + 0.3, s + sec.length
                s += sec.length
        n = max(2, int((hi - lo) / 0.2))
        mid = [along(edge, lo + (hi - lo) * k / n) for k in range(n + 1)]
        side = lambda s, m=mid: [(x - s * math.sin(h), y + s * math.cos(h)) for x, y, h in m]  # noqa: E731
        out[gy.vda_zone_id(z)] = side(width) + side(-width)[::-1]
    return out


class GoodyearWorld(CallingWorld):
    """One AGV at the front HOME slot, no rear scanner. Its messages go to and come from `hub`."""
    JOB_ARGS = {**CallingWorld.JOB_ARGS, "no_trolley_run": True}

    def __init__(self, state_dir, serial="agv1", hub=None, g=None, zones=None):
        self.serial, self.hub, self.header, self.passed = serial, hub, 0, []
        pathlib.Path(state_dir).mkdir(parents=True, exist_ok=True)
        super().__init__(SITE, g or graph())
        self.zone_polys = zones or zone_polygons()
        self.job.configure_site(self.job._site_cfg["params"],
                                lambda trip: trr.compile_trip(trip, SITE, self.g, release=self.zone_polys),
                                zones_fn=lambda: self.zone_polys)
        self.job.zones = zmod.ZoneClient(str(state_dir), zone_set_id=gy.ZONE_SET_ID)
        self.job.payload.trip_ended("start-up")
        self.trolley, self.rear_clear = "unknown", None
        self.core = bridge_core.BridgeCore(SITE, "gvi", serial)
        self._bridge_t = -1.0
        self.bodies = []                    # every state published

    def tape(self):
        """At a fork the AGV's own tape stays at 0 and the other shows on the far side from its order."""
        r = self.route
        for n in (r.nodes if r else ()):
            if n["S_fork"] <= self.S < n["S"]:
                side = trr.side_at(n, SITE["CIRCUITS"][r.circuit]["steers"])
                return CROSS if not side else FORK_NEG if side == "left" else FORK
        return CENTRED

    # -- the bridge node, without ROS: 10 Hz --------------------------------------------------
    def receive(self, name, body):
        raw = json.dumps(body).encode()
        acts = ([self.core.on_order(raw, False, self.t)] if name == "order"
                else self.core.on_responses(raw, False))
        for act in acts:
            if act is not None and act[0] == "depart":
                self.job.order_request(act[1], act[2])
            elif act is not None:
                self.job.zone_response(act[1], act[2])

    def tick(self, **over):
        out = super().tick(**over)
        if getattr(self, "core", None) is not None and self.t - self._bridge_t >= 0.1:
            self._bridge_t = self.t
            self.bridge()
        return out

    def bridge(self):
        self.job.zone_link(self.t)
        j = self.job
        self.core.on_order_state({**j.order_snapshot(), "driving": j.state == lj.RUNNING, "trolley": 0,
                                  "rear_field": 0}, self.t)
        body = vda_state.build_state(self.core.view(
            self.t, mode=7, layer_ready=True, panel_valid=True, panel_auto=True, line_state=j.state,
            hold_cause=j.hold_cause, field_fresh=True, protective_clear=True), SITE)
        if self.core.state_due(body, self.t):
            self.header += 1
            self.core.ring.sent(self.header, self.t)
            self.bodies.append(body)
            if self.hub is not None:
                self.hub.up(self.serial, {"headerId": self.header, **body}, self.t)


class Hub:
    """The broker and the main station."""

    def __init__(self, tmp_path, serials=("agv1",)):
        self.worlds, self.now, self.sent = {}, 0.0, []
        n = iter(range(10 ** 6))
        cfg = {"agvs": list(serials), "send_orders": True, "state_dir": str(tmp_path / "station")}
        self.station = Station(cfg, self, 0.0, stamp=lambda: f"20261222T{next(n):06d}")

    def publish(self, topic, body):
        _v, _3, _man, serial, name = topic.split("/")
        self.sent.append((serial, name, body))
        self.worlds[serial].receive(name, body)

    def up(self, serial, body, now):
        self.station.on_message(f"vda5050/v3/gvi/{serial}/state", json.dumps(body), now)


def start_up(w):
    """The START at HOME that says no trolley is on (service start), then SETTLING."""
    w.tick(start_edge=True)
    w.drive(SETTLE + 0.5)
