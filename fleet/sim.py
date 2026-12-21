"""Three virtual AGVs on the Goodyear routes, driven only through the TrafficManager API.

    python3 -m fleet.sim                      # 21 h, deck assumptions, 3 seeds
    python3 -m fleet.sim --v 0.7 --cap 16     # faster / bigger lorries

Each virtual AGV obeys only what the manager released (Grant.until) and reports its progress every
tick, the way the VDA state would. Optional WiFi dropouts check the fail-safe: an AGV that misses
its grants drives on to the end of what it already had and stops there.

Checked every tick: no AGV drives past its release, no two trains on one section, no wait-for
cycle. Reported: AGV utilisation, call-to-arrival time per line, and time lost to traffic.
"""

from __future__ import annotations

import argparse
import random
import statistics

from fleet import goodyear as gy
from fleet.traffic import TrafficManager


class VirtualAgv:
    def __init__(self, name: str, route, s: float):
        self.name, self.route, self.s = name, route, s
        self.stops = []  # (s, label) still to do on this route
        self.dwell = 0.0
        self.at_stop = None
        self.lorry = False
        self.until = s
        self.job = None  # (line, call time)
        self.busy = 0.0
        self.traffic_wait = 0.0
        self.offline_until = -1.0

    @property
    def train(self) -> float:
        return gy.TRAIN if self.lorry else gy.BARE


def run(
    v=0.5,
    cap=12,
    swap=60.0,
    hook=30.0,
    paint=20.0,
    hours=21.0,
    seed=1,
    jitter=0.25,
    peak=False,
    dropouts=True,
    dt=0.5,
    lookahead=18.0,
):
    rnd = random.Random(seed)
    T = hours * 3600.0
    tm = TrafficManager(gy.zones(), lookahead=lookahead)
    routes = {line: gy.route(line) for line in gy.LINES}
    home = gy.home_route()

    # place three AGVs nose to tail in the home slots
    agvs, s = [], home.length
    for k in range(3):
        name = f"agv{k + 1}"
        tm.add_agv(name, home, s, gy.BARE, 0.0)
        agvs.append(VirtualAgv(name, home, s))
        s = min(sp.s0 for sp in home.spans_covering(s - gy.BARE - tm.release_margin, s)) - 0.01

    calls = []
    for line, (ct, loops) in gy.LINES.items():
        every = (ct * 12 if peak else 1260 * 60 / loops) * cap / 12
        t = rnd.uniform(0, every)
        while t < T:
            calls.append((t, line))
            t += every * rnd.uniform(1 - jitter, 1 + jitter)
    calls.sort()

    pending, ci, now = [], 0, 0.0
    resp = {line: [] for line in gy.LINES}
    trips, violations, cycles = 0, [], []
    last_move, stuck = 0.0, False
    while now < T:
        while ci < len(calls) and calls[ci][0] <= now:
            pending.append(calls[ci])
            ci += 1
        # dispatch: the AGV standing at the end of its route (the front home slot) takes the oldest call
        for a in agvs:
            seen = tm.agvs[a.name]  # dispatch on what the station knows, and only to an AGV it can reach
            if (
                a.job is None
                and pending
                and now >= a.offline_until
                and a.dwell <= 0
                and seen.s >= seen.route.length - 1e-3
            ):
                t_call, line = pending.pop(0)
                tm.assign(a.name, routes[line], now)
                a.route, a.s, a.until, a.job = routes[line], 0.0, 0.0, (line, t_call)
                a.stops = list(routes[line].stops)
        grants = tm.step(now)
        if c := tm.deadlocks():
            cycles.append((now, c))
        moved = False
        for a in agvs:
            online = now >= a.offline_until
            if online:
                a.until = grants[a.name].until
            if a.job:
                a.busy += dt
            if a.dwell > 0:
                a.dwell -= dt
                if a.dwell <= 0:
                    _, label = a.stops.pop(0)
                    if label == "hook":
                        a.lorry = True
                    elif label == "paint drop":
                        a.lorry = False
                    tm.stop_done(a.name, now)
            elif a.stops and a.s >= a.stops[0][0] - 1e-6:
                label = a.stops[0][1]
                a.dwell = hook if label == "hook" else paint if label == "paint drop" else swap
                if label.startswith("swap"):
                    line, t_call = a.job
                    resp[line].append((now - t_call) / 60)
            elif a.s < a.route.length - 1e-6:
                goal = min(a.route.length, a.stops[0][0] if a.stops else a.route.length)
                ns = min(a.s + v * dt, goal, a.until)
                if ns > a.s + 1e-9:
                    moved = True
                elif a.job and a.until < goal - 1e-6:
                    a.traffic_wait += dt
                a.s = max(a.s, ns)
            elif a.job:
                a.job = None
                trips += 1
            if online:
                tm.update(a.name, a.s, now, train=a.train)
            if dropouts and online and rnd.random() < dt / 1800:  # ~one 8 s WiFi drop per AGV per 30 min
                a.offline_until = now + 8.0
        _check(tm, agvs, now, violations)
        if moved or not pending:
            last_move = now
        elif now - last_move > 300:
            stuck = True
            break
        now += dt
    flat = sorted(x for v_ in resp.values() for x in v_)
    return {
        "trips": trips,
        "calls": len(calls),
        "unserved": len(pending),
        "util": statistics.mean(a.busy / now for a in agvs),
        "resp_mean": statistics.mean(flat) if flat else float("nan"),
        "resp_p95": flat[int(0.95 * len(flat))] if flat else float("nan"),
        "resp_max": flat[-1] if flat else float("nan"),
        "traffic_wait_per_trip": sum(a.traffic_wait for a in agvs) / max(trips, 1) / 60,
        "violations": violations,
        "deadlocks": cycles,
        "stuck": stuck,
        "overruns": sum(x.overruns for x in tm.agvs.values()),
    }


def _check(tm: TrafficManager, agvs, now, out):
    owner = {}
    for a in agvs:
        locks = tm.locks_of(a.name)
        for sp in a.route.spans_covering(max(0.0, a.s - a.train), a.s + 1e-6):
            if sp.id not in locks:
                out.append((now, a.name, f"on {sp.id} without holding it"))
            if sp.id in owner and owner[sp.id] != a.name:
                out.append((now, a.name, f"shares {sp.id} with {owner[sp.id]}"))
            owner[sp.id] = a.name
        if a.s > a.until + 0.05 and now >= a.offline_until:
            out.append((now, a.name, f"past release {a.s:.2f} > {a.until:.2f}"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--v", type=float, default=0.5, help="average speed m/s")
    ap.add_argument("--cap", type=int, default=12, choices=(12, 16), help="tyres per lorry")
    ap.add_argument("--swap", type=float, default=60.0, help="lorry swap at the line, s")
    ap.add_argument("--hours", type=float, default=21.0)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--peak", action="store_true", help="all lines running at C/T")
    ap.add_argument("--no-dropouts", action="store_true")
    args = ap.parse_args()
    for seed in range(1, args.seeds + 1):
        r = run(
            v=args.v,
            cap=args.cap,
            swap=args.swap,
            hours=args.hours,
            seed=seed,
            peak=args.peak,
            dropouts=not args.no_dropouts,
        )
        print(
            f"seed {seed}: trips {r['trips']}/{r['calls']} unserved {r['unserved']} util {r['util']:.0%} "
            f"call->arrive mean {r['resp_mean']:.1f} p95 {r['resp_p95']:.1f} max {r['resp_max']:.1f} min "
            f"traffic {r['traffic_wait_per_trip']:.2f} min/trip | violations {len(r['violations'])} "
            f"deadlocks {len(r['deadlocks'])} stuck {r['stuck']} overruns {r['overruns']}"
        )


if __name__ == "__main__":
    main()
