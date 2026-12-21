"""Traffic manager for a small AGV fleet on fixed routes: section locks. Pure, no I/O, no ROS.

Runs on the main station. The transport (MQTT / VDA 5050) lives elsewhere and only calls
four methods: `assign` a route, `update` with what the AGV reports, `stop_done` when a station
action finishes, and `step` to get how far every AGV may drive.

Model
-----
A route is an ordered list of sections (id, length). The same physical piece of floor has the
same section id in every route that uses it, so two routes that merge, cross or share a lane
contend for the same id. An AGV reports `s`, metres along its current route, measured at the
front of the AGV. Its train (AGV, plus trolley when towing) occupies [s - train, s].

Rules (manuals: Goodyear traffic notes, 2026-12-04)
1. A section is held by at most one AGV.
2. Lookahead: an AGV locks sections ahead of it until its locked span reaches s + lookahead,
   never past its next pending stop. While it stands at a station it locks nothing new.
3. Zones lock all-or-nothing. A `clear_after` zone (crossing, merge) is also locked together
   with the sections the whole train needs to get out of it: an AGV never waits inside one.
   A station branch is a zone without `clear_after`: one AGV in the branch at a time.
4. A section is released when the train's tail is `release_margin` past its end.
5. AGVs on the main line extend before AGVs on a branch; among equals, the one waiting longest.
6. An AGV that has gone quiet (`stale_after`) or reports bad localization gets no new
   section and its release does not grow. It keeps every section it holds until it reports again.

`until` in a Grant is the distance along the route the AGV may drive to. The VDA layer turns
it into released nodes (fleet/vda_release.py); the AGV must stop at its last released node.
"""

from __future__ import annotations

import dataclasses
import math

EPS = 1e-6


@dataclasses.dataclass(frozen=True)
class Section:
    id: str
    length: float
    branch: bool = False


@dataclasses.dataclass(frozen=True)
class Zone:
    name: str
    sections: frozenset
    clear_after: bool = True


@dataclasses.dataclass(frozen=True)
class Span:
    """One section placed along one route: [s0, s1) in metres from the route start."""

    id: str
    s0: float
    s1: float
    branch: bool


class Route:
    """An ordered list of sections plus the stops (station actions) along it."""

    def __init__(self, name: str, sections: list[Section], stops: list[tuple[float, str]] = ()):
        ids = [x.id for x in sections]
        if len(set(ids)) != len(ids):
            dup = sorted({i for i in ids if ids.count(i) > 1})
            raise ValueError(f"route {name}: a section appears twice: {dup}")
        self.name = name
        self.spans: list[Span] = []
        s = 0.0
        for x in sections:
            self.spans.append(Span(x.id, s, s + x.length, x.branch))
            s += x.length
        self.length = s
        self.stops = sorted((float(p), str(label)) for p, label in stops)
        for p, label in self.stops:
            if not -EPS <= p <= self.length + EPS:
                raise ValueError(f"route {name}: stop {label} at {p:.2f} m is off the route")

    def span_at(self, s: float) -> Span | None:
        for sp in self.spans:
            if sp.s0 - EPS <= s < sp.s1 - EPS:
                return sp
        return self.spans[-1] if self.spans and abs(s - self.length) < 1e-3 else None

    def spans_covering(self, a: float, b: float) -> list[Span]:
        return [sp for sp in self.spans if sp.s1 > a + EPS and sp.s0 < b - EPS]


@dataclasses.dataclass
class Grant:
    agv: str
    until: float  # may drive with its front up to here (metres along the route)
    hold: bool  # True: stale, bad localization or no route - no new sections
    waiting_on: str | None  # section id it wants but somebody else holds
    blocked_by: str | None  # the AGV holding it


@dataclasses.dataclass
class _Agv:
    id: str
    route: Route | None
    s: float
    train: float
    locks: dict  # section id -> (s0, s1) in the current route's coordinates
    stops: list
    last_seen: float
    loc_ok: bool = True
    waiting_since: float | None = None
    waiting_on: str | None = None
    until: float = 0.0
    overruns: int = 0


class TrafficManager:
    def __init__(
        self,
        zones: list[Zone] = (),
        lookahead: float = 18.0,
        release_margin: float = 0.3,
        stale_after: float = 3.0,
    ):
        self.lookahead = lookahead
        self.release_margin = release_margin
        self.stale_after = stale_after
        self.owner: dict[str, str] = {}  # section id -> agv id
        self.agvs: dict[str, _Agv] = {}
        self.zone_of: dict[str, Zone] = {}
        for z in zones:
            for sid in z.sections:
                if sid in self.zone_of:
                    raise ValueError(f"section {sid} is in two zones: {self.zone_of[sid].name}, {z.name}")
                self.zone_of[sid] = z
        self.events: list[tuple[float, str, str]] = []  # (time, agv, text) - for the HMI log

    # ---------------------------------------------------------------- fleet membership
    def add_agv(self, agv: str, route: Route, s: float, train: float, now: float) -> None:
        """Place an AGV that is already standing on `route` at `s`. Locks what its train covers."""
        if agv in self.agvs:
            raise ValueError(f"{agv} already added")
        a = _Agv(agv, route, float(s), float(train), {}, [p for p in route.stops if p[0] >= s - EPS], now)
        for sp in route.spans_covering(s - train, s + EPS):
            holder = self.owner.get(sp.id)
            if holder is not None:
                raise ValueError(f"{agv} placed on {sp.id}, which {holder} holds")
        for sp in route.spans_covering(s - train, s + EPS):
            self.owner[sp.id] = agv
            a.locks[sp.id] = (sp.s0, sp.s1)
        a.until = s
        self.agvs[agv] = a

    def assign(self, agv: str, route: Route, now: float) -> None:
        """Start a new route where the current one ends. Held sections are carried over."""
        a = self.agvs[agv]
        if a.route is not None and a.s < a.route.length - 1e-3:
            raise ValueError(f"{agv} is at {a.s:.2f} m of {a.route.name}, not at its end")
        shift = a.route.length if a.route is not None else a.s
        a.locks = {k: (s0 - shift, s1 - shift) for k, (s0, s1) in a.locks.items()}
        a.route, a.s, a.until = route, 0.0, 0.0
        a.stops = list(route.stops)
        a.waiting_since = a.waiting_on = None
        self._log(now, agv, f"route {route.name}")

    # ---------------------------------------------------------------- what the AGV reports
    def update(self, agv: str, s: float, now: float, train: float | None = None, loc_ok: bool = True) -> None:
        a = self.agvs[agv]
        a.last_seen = now
        a.loc_ok = bool(loc_ok)
        if train is not None:
            a.train = float(train)
        if s > a.until + 0.05:
            a.overruns += 1
            self._log(now, agv, f"overrun: at {s:.2f} m, released to {a.until:.2f} m")
        a.s = max(a.s, float(s))  # progress along a route never goes back
        tail = a.s - a.train - self.release_margin
        for sid, (_s0, s1) in list(a.locks.items()):
            if s1 <= tail + EPS:
                del a.locks[sid]
                if self.owner.get(sid) == agv:
                    del self.owner[sid]

    def stop_done(self, agv: str, now: float) -> None:
        a = self.agvs[agv]
        if a.stops:
            _, label = a.stops.pop(0)
            self._log(now, agv, f"stop {label} done")

    # ---------------------------------------------------------------- the decision
    def step(self, now: float) -> dict[str, Grant]:
        order = sorted(self.agvs.values(), key=lambda a: self._priority(a, now))
        grants: dict[str, Grant] = {}
        for a in order:
            hold = a.route is None or not a.loc_ok or now - a.last_seen > self.stale_after
            if not hold:
                self._extend(a, now)
            end = self._contiguous_end(a)
            # A release is a promise (VDA 5050 cannot take a released node back): holding means it does
            # not grow. To stop an AGV short of its release, the transport sends an instantAction pause.
            a.until = min(end, a.until) if hold else end
            blocker = self.owner.get(a.waiting_on) if a.waiting_on else None
            grants[a.id] = Grant(a.id, a.until, hold, a.waiting_on, blocker)
        return grants

    def deadlocks(self) -> list[list[str]]:
        """Cycles in the wait-for graph. The Goodyear layout should never produce one: alarm if it does."""
        wait = {}
        for a in self.agvs.values():
            if a.waiting_on and self.owner.get(a.waiting_on) not in (None, a.id):
                wait[a.id] = self.owner[a.waiting_on]
        cycles, seen = [], set()
        for start in wait:
            path, x = [], start
            while x in wait and x not in path:
                path.append(x)
                x = wait[x]
            if x in path:
                cyc = path[path.index(x) :]
                key = frozenset(cyc)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cyc)
        return cycles

    def locks_of(self, agv: str) -> dict[str, tuple[float, float]]:
        return dict(self.agvs[agv].locks)

    # ---------------------------------------------------------------- internals
    def _priority(self, a: _Agv, now: float):
        here = a.route.span_at(a.s) if a.route else None
        on_branch = bool(here and here.branch)
        waited = now - a.waiting_since if a.waiting_since is not None else 0.0
        return (on_branch, -waited, a.id)

    def _target(self, a: _Agv) -> float:
        t = min(a.s + self.lookahead, a.route.length)
        if a.stops:
            t = min(t, a.stops[0][0])
        return t

    def _extend(self, a: _Agv, now: float) -> None:
        target = self._target(a)
        spans = a.route.spans
        i = 0
        blocked = None
        while i < len(spans):
            sp = spans[i]
            if sp.s1 <= a.s + EPS or sp.id in a.locks:
                i += 1
                continue
            if sp.s0 >= target - EPS:
                break
            group = self._group(a, i)
            busy = [g.id for g in group if self.owner.get(g.id) not in (None, a.id)]
            if busy:
                blocked = busy[0]
                break
            for g in group:
                self.owner[g.id] = a.id
                a.locks[g.id] = (g.s0, g.s1)
            i += 1
        if blocked is None or self._contiguous_end(a) >= target - EPS:
            a.waiting_since = a.waiting_on = None
        else:
            if a.waiting_on != blocked or a.waiting_since is None:
                a.waiting_since = now
            a.waiting_on = blocked

    def _group(self, a: _Agv, i: int) -> list[Span]:
        """The spans that must be locked together with spans[i]."""
        spans = a.route.spans
        z = self.zone_of.get(spans[i].id)
        if z is None:
            return [spans[i]]
        j = i
        while j < len(spans) and spans[j].id in z.sections:
            j += 1
        group = spans[i:j]
        if z.clear_after:
            out = spans[j - 1].s1 + a.train + self.release_margin
            k = j
            while k < len(spans) and spans[k].s0 < out - EPS:
                group.append(spans[k])
                k += 1
        return group

    def _contiguous_end(self, a: _Agv) -> float:
        if a.route is None:
            return a.s
        end = a.s
        for sp in a.route.spans:
            if sp.s1 <= a.s + EPS:
                continue
            if sp.id not in a.locks:
                break
            end = sp.s1
        if a.stops:
            end = min(end, a.stops[0][0])
        return max(a.s, min(end, a.route.length))

    def _log(self, now: float, agv: str, text: str) -> None:
        self.events.append((now, agv, text))
        if len(self.events) > 5000:
            del self.events[:1000]


def split(edge: str, length: float, block: float, branch: bool = False) -> list[Section]:
    """Cut an edge into sections no longer than `block` metres: `edge#0`, `edge#1`, ..."""
    n = max(1, math.ceil(length / block - 1e-9))
    return [Section(f"{edge}#{k}", length / n, branch) for k in range(n)]
