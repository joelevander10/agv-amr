"""
tools/fleet_traffic.py — traffic manager for the VDA 5050 test fleet
=====================================================================
Fleet-manager side of traffic control (no MQTT here: tools/vda5050_fleet_test.py
feeds it the AGV states and sends what it returns).

Tags (README 11b), merge k = where CABANG k joins the main line again:
  00Ek  wait tag in branch k (double tag, SLOW tag 0014 before it)
  01Ek  wait tag on the main line before merge k
  00Fk  exit tag after merge k: the AGV is clear, the zone is free again
Zone k = from either wait tag to 00Fk. One AGV at a time.

How it works
------------
* An order is sent released up to its first wait tag (base); the rest is the
  horizon (released false). The AGV stops at that wait tag unless the fleet
  releases more in time.
* Request: an AGV asks for zone k once it has passed the node just before its
  wait tag (for the first zone: at once). The fleet then usually releases it
  before it gets there - no stop.
* Grant: zone free -> the requester chosen by the priority rule gets it: an
  order update (same orderId, orderUpdateId + 1, starting at the wait tag)
  releases up to and including its next wait tag (or the whole rest).
* Free: the holder reports lastNode = 00Fk (or the order ends) -> zone free.
An AGV asks for its next zone only after leaving the previous one, so two AGVs
never block each other (no deadlock).

Priority rules: main (default: an AGV on the main line goes before one coming
out of a branch), fifo (first to ask), branch (AGV coming out of a branch
first), agv (higher AGV priority number first); ties -> first to ask. A rule
decides between AGVs that are asking; a free zone with only one asker goes to it.

Routes (default; override with a JSON file {"point_3": [...], "main": [...]}):
each branch is assumed to join the main line again right after itself (fork k,
branch k, merge k, fork k+1 ...). Only merges that have their tags laid
(merges list) are put in the orders - a wait tag that is not on the floor would
never be read.
"""
import time


def norm(node_id):
    s = str(node_id).strip().upper()
    h = s[2:] if s.startswith("0X") else s
    if h and len(h) <= 4 and all(c in "0123456789ABCDEF" for c in h):
        return h.zfill(4)
    return s


def zone_of(node_id):
    """'00E3' / '01E3' (wait) / '00F3' (exit) -> 3; anything else -> None."""
    n = norm(node_id)
    if len(n) == 4 and n[:3] in ("00E", "01E", "00F") and n[3] in "123456789ABCDEF":
        return int(n[3], 16)
    return None


def is_wait(node_id):
    n = norm(node_id)
    return zone_of(n) is not None and n[:3] in ("00E", "01E")


def exit_tag(zone):
    return f"00F{zone:X}"


def build_route(line, merges, start="0000", routes=None):
    """Node list for a trip to line point_n (None / "main" = main loop)."""
    key = line or "main"
    if routes and key in routes:
        # first entry = the start (replaced by where the AGV is now)
        return [norm(start)] + [x if str(x).startswith("point_") else norm(x) for x in routes[key][1:]]
    n = int(line.split("_")[1]) if line and str(line).startswith("point_") else None
    nodes = [norm(start)]
    if n is not None and n not in merges:
        nodes.append(line)          # names the line (its own wait tag is not laid yet)
    for k in sorted(merges):
        nodes += [f"00E{k:X}" if k == n else f"01E{k:X}", exit_tag(k)]
    nodes.append("0000")
    return nodes


def order_body(oid, upd, tags, released_upto, first_seq=0):
    """VDA 5050 order: nodes tags[i] (sequenceId first_seq + 2i), released
    for i <= released_upto; edges between them, released if both ends are."""
    nodes = [{"nodeId": t, "sequenceId": first_seq + 2 * i, "released": i <= released_upto, "actions": []}
             for i, t in enumerate(tags)]
    edges = [{"edgeId": f"{a}-{b}", "sequenceId": first_seq + 2 * i + 1, "released": i + 1 <= released_upto,
              "startNodeId": a, "endNodeId": b, "actions": []} for i, (a, b) in enumerate(zip(tags, tags[1:]))]
    return {"orderId": oid, "orderUpdateId": upd, "nodes": nodes, "edges": edges}


class _Order:
    def __init__(self, oid, tags, released_upto):
        self.oid, self.tags, self.upd, self.rel = oid, list(tags), 0, released_upto
        self.accepted = False

    def seq(self, i):
        return 2 * i

    def next_wait_after(self, i):
        return next((j for j in range(i + 1, len(self.tags)) if is_wait(self.tags[j])), None)


class TrafficManager:
    RULES = ("fifo", "main", "branch", "agv")

    def __init__(self, rule="main", enabled=True, clock=time.monotonic):
        self.rule, self.enabled, self.clock = rule, enabled, clock
        self.orders = {}       # agv key -> _Order
        self.holder = {}       # zone -> agv key
        self.requests = {}     # (agv key, zone) -> (time asked, wait tag)
        self.priority = {}     # agv key -> number (rule "agv")
        self.notes = []

    def _note(self, text):
        self.notes.append(text)

    # ── orders ───────────────────────────────────────────────────────────────
    def new_order(self, key, oid, tags):
        """Body of the first order: released up to the first wait tag when
        traffic control is on, else all released."""
        first_wait = next((i for i, t in enumerate(tags) if i > 0 and is_wait(t)), None)
        upto = len(tags) - 1 if (not self.enabled or first_wait is None) else first_wait
        self.drop(key)
        self.orders[key] = _Order(oid, tags, upto)
        return order_body(oid, 0, tags, upto)

    def drop(self, key):
        self.orders.pop(key, None)
        for z in [z for z, k in self.holder.items() if k == key]:
            del self.holder[z]
            self._note(f"zone {z} free ({key} order ended)")
        for rk in [rk for rk in self.requests if rk[0] == key]:
            del self.requests[rk]

    def _update(self, key, o, new_upto):
        """Order update from the stitching node (last released) up to new_upto."""
        stitch = o.rel
        o.upd += 1
        o.rel = new_upto
        tags = o.tags[stitch:]
        return order_body(o.oid, o.upd, tags, new_upto - stitch, first_seq=o.seq(stitch))

    # ── each cycle ───────────────────────────────────────────────────────────
    def tick(self, states):
        """states: agv key -> last VDA 5050 state. Returns [(agv key, order body)]."""
        out = []
        now = self.clock()
        for key, o in list(self.orders.items()):
            s = states.get(key) or {}
            if s.get("orderId") != o.oid:
                continue
            o.accepted = True
            last = int(s.get("lastNodeSequenceId", 0))
            if not s.get("nodeStates"):
                self.drop(key)                       # finished / cancelled
                continue
            # free zones this AGV has left
            for z, k in list(self.holder.items()):
                if k != key:
                    continue
                ex = next((i for i, t in enumerate(o.tags) if norm(t) == exit_tag(z)), None)
                if ex is not None and last >= o.seq(ex):
                    del self.holder[z]
                    self._note(f"zone {z} free: {key} passed {exit_tag(z)}")
            if not self.enabled:
                if o.rel < len(o.tags) - 1:
                    out.append((key, self._update(key, o, len(o.tags) - 1)))
                continue
            # ask for the zone at the end of the base
            running = any(i.get("infoType") == "agvMode" and i.get("infoDescription") == "RUNNING"
                          for i in s.get("informations", []))
            if o.rel < len(o.tags) - 1 and is_wait(o.tags[o.rel]):
                z = zone_of(o.tags[o.rel])
                # only an AGV on its way (RUNNING) asks: one waiting for START at
                # the homepost must not lock a zone
                if running and last >= o.seq(o.rel - 1) and (key, z) not in self.requests:
                    self.requests[(key, z)] = (now, norm(o.tags[o.rel]))
                    self._note(f"{key} asks for zone {z} (wait tag {norm(o.tags[o.rel])})")
        if not self.enabled:
            return out
        # grant free zones
        for z in sorted({z for _, z in self.requests}):
            if z in self.holder:
                continue
            cands = [(k, t, w) for (k, zz), (t, w) in self.requests.items() if zz == z and k in self.orders]
            if not cands:
                continue
            key, _, w = self._pick(cands)
            o = self.orders[key]
            nxt = o.next_wait_after(o.rel)
            upto = nxt if nxt is not None else len(o.tags) - 1
            self.holder[z] = key
            del self.requests[(key, z)]
            out.append((key, self._update(key, o, upto)))
            others = [k for k, _, _ in cands if k != key]
            self._note(f"zone {z} -> {key} (rule {self.rule}), released up to {norm(o.tags[upto])}"
                       + (f"; waiting: {', '.join(others)}" if others else ""))
        return out

    def _pick(self, cands):
        cands = sorted(cands, key=lambda c: c[1])                       # first to ask
        if self.rule == "main":
            cands.sort(key=lambda c: 0 if c[2].startswith("01E") else 1)
        elif self.rule == "branch":
            cands.sort(key=lambda c: 0 if c[2].startswith("00E") else 1)
        elif self.rule == "agv":
            cands.sort(key=lambda c: -int(self.priority.get(c[0], 0)))
        return cands[0]

    def zones(self):
        zs = sorted(set(self.holder) | {z for _, z in self.requests})
        return [{"zone": z, "holder": self.holder.get(z),
                 "waiting": [k for (k, zz), _ in sorted(self.requests.items(), key=lambda kv: kv[1][0]) if zz == z]}
                for z in zs]
