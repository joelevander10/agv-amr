"""Three virtual AGVs on the Goodyear routes, run the way the real system will run: each AGV asks for
VDA 5050 RELEASE zones in its state, the main station answers through ZoneAuthority and hands out jobs
through Dispatcher, and between zones the AGVs keep their distance with the scanner (a measured stop
behind the train ahead), not with section locks.

    python3 -m fleet.zone_sim                  # 21 h, 0.7 m/s, 12 tyres, 3 seeds
    python3 -m fleet.zone_sim --v 0.5 --cap 16

The virtual AGV does what amr_line/zones.py and trip_route.release_zones do on the vehicle: it asks
`lead` metres before a zone (or when it leaves the last stop inside that distance), stops at the zone
edge until GRANTED, and drops the request once its tail is out. It may stop at a dock inside a station
branch zone and keeps the branch until it has left (vehicle work V2 in fleet/README.md).

Checked every tick: no two trains overlap, no zone has two AGVs inside, no wait-for cycle, nothing
stands still for 5 minutes while there is work. Reported as fleet/sim.py does, plus waits at zone gates.
"""

from __future__ import annotations

import argparse
import random
import statistics

from fleet import dispatch as dsp
from fleet import goodyear as gy
from fleet.zone_authority import GRANTED, ZoneAuthority

GAP = 1.0  # scanner distance to the train ahead, m
GATE = 0.3  # measured stop this far before a zone edge, m
LEAD = 10.0  # station.zone_lead_m
HOME_EDGES = ("up_d", "h12", "h23")


class Agv:
    def __init__(self, name, s):
        self.name = name
        self.line = None
        self.route = gy.home_route()
        self.s = s
        self.lorry = False
        self.stops = []
        self.dwell = 0.0
        self.stop_label = None
        self.crossings = []
        self.entries = {}  # rid -> status, what the state lists
        self.order_id = ""
        self.last_node = gy.HOME_NODE
        self.remaining = []
        self.n = 0
        self.gate_wait = 0.0
        self.follow_wait = 0.0
        self.busy = 0.0
        self.moving = False
        self.blocked_for = 0.0
        self.status = "home"

    @property
    def train(self):
        # The empty lorry is hooked at the front HOME slot from the supermarket lane beside it (layout to
        # confirm on site): the train grows to its full length as the AGV pulls it out, so it never
        # overlaps the AGV queued behind.
        if not self.lorry:
            return gy.BARE
        if self.line and self.s < gy.TRAIN:  # the lorry joins the lane at the slot's exit (s = 0)
            return self.s - min(self.s - gy.BARE, max(0.0, self.s - gy.TRAIN))
        return gy.TRAIN

    def start(self, line, order_id, routes):
        self.line, self.route, self.s = line, routes[line], 0.0
        self.stops = list(self.route.stops)
        self.crossings = [dict(c, rid=None, done=False) for c in gy.crossings(line)]
        self.order_id, self.n = order_id, 0
        self.last_node = gy.HOME_NODE
        self.remaining = [gy.dock_node(line), gy.PAINT_NODE, gy.HOME_NODE]

    def state(self, header):
        return {
            "headerId": header,
            "orderId": self.order_id,
            "lastNodeId": self.last_node,
            "nodeStates": [{"nodeId": n} for n in self.remaining],
            "driving": self.moving,
            "operatingMode": "AUTOMATIC",
            "errors": [],
            "zoneRequests": [
                {"requestId": r, "zoneId": r.split(":")[-2], "zoneSetId": gy.ZONE_SET_ID, "requestStatus": st}
                for r, st in self.entries.items()
            ],
        }

    def ask(self, c):
        self.n += 1
        c["rid"] = f"{self.order_id}:{c['zone']}:{self.n}"
        self.entries[c["rid"]] = "REQUESTED"


def footprint(a, home, lo=None, hi=None):
    """[(section id, from, to)] covered by [lo, hi] on a's route (default: its train); the part before 0
    lies at the end of the HOME slots."""
    lo = a.s - a.train if lo is None else lo
    hi = a.s if hi is None else hi
    out = []
    for sp in a.route.spans:
        x0, x1 = max(lo, sp.s0), min(hi, sp.s1)
        if x1 > x0:
            out.append((sp.id, x0 - sp.s0, x1 - sp.s0))
    if lo < 0 and a.route is not home:
        for sp in home.spans:
            x0, x1 = max(home.length + lo, sp.s0), min(home.length + min(hi, 0.0), sp.s1)
            if x1 > x0:
                out.append((sp.id, x0 - sp.s0, x1 - sp.s0))
    return out


def overlap(f1, f2):
    for sid, a, b in f1:
        for sid2, c, d in f2:
            if sid == sid2 and (sid == gy.CROSSING or (a < d - 1e-6 and c < b - 1e-6)):
                return True
    return False


def run(
    v=0.7,
    cap=12,
    swap=60.0,
    hook=30.0,
    paint=20.0,
    hours=21.0,
    seed=1,
    jitter=0.25,
    peak=False,
    dt=0.5,
    state_every=1.0,
    record=None,
):
    """record(now, agvs, za, disp, missed), if given, is called once a second (the replay viewer)."""
    rnd = random.Random(seed)
    T = hours * 3600.0
    routes = {line: gy.route(line) for line in gy.LINES}
    home = gy.home_route()
    agvs = []
    s = home.length
    for k in range(3):
        agvs.append(Agv(f"agv{k + 1}", s))
        s -= gy.BARE + GAP + 0.2
    by = {a.name: a for a in agvs}
    seq = [0]

    def make_id(line):
        seq[0] += 1
        return f"{line.replace('.', '_')}-{seq[0]}"

    disp = dsp.Dispatcher(gy.LINES, [a.name for a in agvs], make_id)

    def approach(agv, zone, state):
        job = disp.jobs.get(agv)
        if not job:
            return "main"
        last = {gy.HOME_NODE: 1, gy.dock_node(job["line"]): 2, gy.PAINT_NODE: 3}.get(
            state.get("lastNodeId"), 1
        )
        return gy.approach(job["line"], last, zone)

    za = ZoneAuthority(gy.ZONE_SET_ID, gy.vda_zones(), [a.name for a in agvs], approach, now=0.0)

    calls = []
    for line, (ct, loops) in gy.LINES.items():
        every = (ct * 12 if peak else 1260 * 60 / loops) * cap / 12
        t = rnd.uniform(0, every)
        while t < T:
            calls.append((t, line))
            t += every * rnd.uniform(1 - jitter, 1 + jitter)
    calls.sort()

    durations = {"hook": hook, "paint": paint, "swap": swap}
    states, header = {}, {a.name: 0 for a in agvs}
    resp = {line: [] for line in gy.LINES}
    violations, cycles, ci, now, missed = [], [], 0, 0.0, 0
    next_state = next_rec = 0.0
    last_move, stuck = 0.0, False
    home_start = home_starts(routes)
    while now < T:
        while ci < len(calls) and calls[ci][0] <= now:
            ok, _ = disp.call(calls[ci][1], calls[ci][0])
            missed += not ok  # the line called again before its last call was served: it starves
            ci += 1
        # AGV -> station: states (1 Hz) and the station's answers.
        if now >= next_state:
            next_state = now + state_every
            for a in agvs:
                header[a.name] += 1
                st = a.state(header[a.name])
                states[a.name] = (st, now)
                for agv, rid, grant in za.on_state(a.name, st, now):
                    if grant == GRANTED and rid in by[agv].entries:
                        by[agv].entries[rid] = GRANTED
            for agv, rid, grant in za.tick(now):
                if grant == GRANTED and rid in by[agv].entries:
                    by[agv].entries[rid] = GRANTED
            for agv, line, oid in disp.tick(states, now):
                by[agv].start(line, oid, routes)
            if c := za.deadlock():
                cycles.append((now, c))
        moved = False
        for a in agvs:
            moved |= step_agv(a, agvs, home, home_start, dt, v, durations)
        _check(agvs, home, now, violations)
        if record is not None and now >= next_rec:
            next_rec = now + 1.0
            record(now, agvs, za, disp, missed)
        work = disp.calls or disp.jobs
        if moved or not work:
            last_move = now
        elif now - last_move > 300 and not any(a.dwell > 0 for a in agvs):
            stuck = True
            break
        now += dt
    for line, call_t, fin in disp.done:
        resp[line].append((fin - call_t) / 60)
    flat = sorted(x for v_ in resp.values() for x in v_ if x)
    return {
        "trips": len(disp.done),
        "calls": len(calls),
        "unserved": len(disp.calls),
        "missed": missed,
        "util": statistics.mean(a.busy / now for a in agvs),
        "cycle_mean": statistics.mean(flat) if flat else float("nan"),
        "cycle_p95": flat[int(0.95 * len(flat))] if flat else float("nan"),
        "gate_wait_per_trip": sum(a.gate_wait for a in agvs) / max(len(disp.done), 1) / 60,
        "follow_wait_per_trip": sum(a.follow_wait for a in agvs) / max(len(disp.done), 1) / 60,
        "violations": violations,
        "deadlocks": cycles,
        "stuck": stuck,
        "events": za.events[-5:],
    }


def home_starts(routes):
    """Per line: s where its route enters the HOME slots (a job ends there once the stops are done)."""
    return {
        line: r.length - sum(sp.s1 - sp.s0 for sp in r.spans if sp.id.split("#")[0] in HOME_EDGES)
        for line, r in routes.items()
    }


def step_agv(a, agvs, home, home_start, dt, v, durations, lead=LEAD):
    """Move one AGV by dt: dwell at stops, ask for zones `lead` m ahead, stop at a zone edge until
    GRANTED, drop the request once the tail is out, keep GAP to the train ahead. durations[label] is the
    dwell for "hook", "paint" and "swap" (a number, or a callable(a) for a time drawn per stop; math.inf
    waits until something sets a.dwell). Returns True if it moved."""
    a.moving = False
    a.status = "home" if not a.line else "drive"
    if a.line:
        a.busy += dt
    if a.dwell > 0:
        a.status = a.stop_label or "stop"
        a.dwell -= dt
        if a.dwell <= 0:
            p, label = a.stops.pop(0)
            if label == "hook":
                a.lorry = True
            elif label == "paint drop":
                a.lorry = False
                a.last_node = gy.PAINT_NODE
                a.remaining = [gy.HOME_NODE]
            else:
                a.last_node = gy.dock_node(a.line)
                a.remaining = [gy.PAINT_NODE, gy.HOME_NODE]
            for c in a.crossings:  # leaving a stop within lead of a zone: ask now (13.2)
                if c["rid"] is None and p <= c["S_in"] and c["S_in"] - p <= lead:
                    a.ask(c)
        return False
    if a.stops and a.s >= a.stops[0][0] - 1e-6:
        label = a.stops[0][1]
        a.stop_label = {"hook": "hook", "paint drop": "paint"}.get(label, "swap")
        d = durations[a.stop_label]
        a.dwell = d(a) if callable(d) else d
        a.status = a.stop_label
        return False
    for c in a.crossings:
        # A zone past the next stop is asked when the AGV leaves that stop (above), never on the way in:
        # otherwise it would hold, for example, the main-line merge after a branch while the operator
        # hitches the trolley (as amr_line trip_route.release_zones does: ask_at the last stop).
        beyond_stop = a.stops and a.stops[0][0] <= c["S_in"]
        if c["rid"] is None and not c["done"] and not beyond_stop and a.s >= c["S_in"] - lead:
            a.ask(c)
        if c["rid"] and not c["done"] and a.s - a.train >= c["S_out"] + 0.1:
            a.entries.pop(c["rid"], None)
            c["done"] = True
    goal = a.route.length
    if a.stops:
        goal = min(goal, a.stops[0][0])
    for c in a.crossings:  # a zone edge not granted: measured stop before it (not one past the next stop)
        if a.stops and a.stops[0][0] <= c["S_in"]:
            break
        if not c["done"] and a.entries.get(c["rid"]) != GRANTED and a.s <= c["S_in"]:
            goal = min(goal, c["S_in"] - GATE)
            break
    if a.s >= goal - 1e-6:
        if a.s < a.route.length - 1e-6 and goal < a.route.length:
            a.gate_wait += dt if a.line else 0.0
            a.status = "gate" if a.line else "home"
        _finish(a, home_start)
        return False
    ns = min(a.s + v * dt, goal)
    ahead = footprint(a, home, a.s, ns + GAP)
    if any(overlap(ahead, footprint(b, home)) for b in agvs if b is not a):
        a.follow_wait += dt if a.line else 0.0
        a.blocked_for += dt
        a.status = "follow" if a.line else "queue"
        _finish(a, home_start)
        return False
    a.blocked_for = 0.0
    a.s = ns
    a.moving = True
    return True


def _finish(a, home_start):
    """At HOME: the job ends once the AGV stands in the HOME slots (front reached, or queued behind)."""
    if a.line and a.s >= home_start[a.line] and not a.stops:
        a.line = None
        a.remaining = []
        a.last_node = gy.HOME_NODE


def _check(agvs, home, now, out):
    for i, a in enumerate(agvs):
        for b in agvs[i + 1 :]:
            if overlap(footprint(a, home), footprint(b, home)):
                out.append((now, f"{a.name} and {b.name} overlap"))
    inside = {}
    for a in agvs:
        for c in a.crossings:
            if c["rid"] and not c["done"] and a.s > c["S_in"] and a.s - a.train < c["S_out"]:
                if c["zone"] in inside and inside[c["zone"]] != a.name:
                    out.append((now, f"{a.name} and {inside[c['zone']]} both inside {c['zone']}"))
                inside[c["zone"]] = a.name
                if a.entries.get(c["rid"]) != GRANTED:
                    out.append((now, f"{a.name} inside {c['zone']} without a grant"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--v", type=float, default=0.7, help="average speed m/s")
    ap.add_argument("--cap", type=int, default=12, choices=(12, 16), help="tyres per lorry")
    ap.add_argument("--swap", type=float, default=60.0)
    ap.add_argument("--hours", type=float, default=21.0)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--peak", action="store_true")
    args = ap.parse_args()
    for seed in range(1, args.seeds + 1):
        r = run(v=args.v, cap=args.cap, swap=args.swap, hours=args.hours, seed=seed, peak=args.peak)
        print(
            f"seed {seed}: trips {r['trips']}/{r['calls']} missed {r['missed']} unserved {r['unserved']} "
            f"util {r['util']:.0%} "
            f"call->home mean {r['cycle_mean']:.1f} p95 {r['cycle_p95']:.1f} min | zone gate "
            f"{r['gate_wait_per_trip']:.2f} follow {r['follow_wait_per_trip']:.2f} min/trip | violations "
            f"{len(r['violations'])} deadlocks {len(r['deadlocks'])} stuck {r['stuck']}"
        )
        for v_ in r["violations"][:5]:
            print("   ", v_)


if __name__ == "__main__":
    main()
