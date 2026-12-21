"""The main station's side of VDA 5050 3.0 RELEASE zones, for several zones and AGVs. Pure: no MQTT,
no clock (the caller passes `now`, station monotonic seconds).

The AGV side is amr_line/zones.py; the message rules are manuals/contract-v1.6.md section 13, which this
generalises from the one CLUSTER zone of site 103 to every zone of a site (Goodyear: station branches,
merges, the spur crossing).

    on_state(agv, state, now)   -> responses to send now: [(agv, requestId, grantType)]
    tick(now)                   -> responses due without a new state (grants after a timeout, resends)
    station_reconnected()       -> the station's own MQTT client reconnected: every holder's link is broken
    operator_clear(zone, now)   -> free a zone whose release is unconfirmed (13.5, 13.8)
    operator_revoke(zone, now)  -> REVOKED to its holder (13.7, 13.8)
    operator_resolve(now)       -> end a CRITICAL two-holders freeze after the floor check (13.9)
    status(now) / to_dict() / ZoneAuthority.from_dict(...)

Arbitration (owner 2026-12-21: "main line first, then first called"):
    a free zone goes to the waiting request whose AGV comes from the main line; among those, the oldest
    by the station time it was first seen; then the AGV name, so a decision never depends on dict order.
    A request from an AGV that has been quiet for more than GRANT_FRESH_S is passed over: it could not
    hear the grant, and the zone would sit idle.
A zone is held from the first GRANTED until the holder's state stops listing the request with the link
unbroken (13.5); with the link broken it stays held, "release unconfirmed", until an operator clears it.
Nothing here moves a vehicle: a zone only adds stops. The scanners stay the safety function.
"""

from __future__ import annotations

import re

GRANTED, QUEUED, REJECTED, REVOKED = "GRANTED", "QUEUED", "REJECTED", "REVOKED"
REQUESTED = "REQUESTED"
MAIN, BRANCH = "main", "branch"

RESEND_S = 1.0  # 13.3: at most once per second per requestId
LINK_GAP_S = 60.0  # 13.5 rule 3
OFFLINE_REVOKE_S = 60.0  # 13.8: an OFFLINE holder may be revoked only after this
GRANT_FRESH_S = 5.0  # a waiting AGV must have been heard this recently to be granted
STARTUP_WAIT_S = 3.0  # 13.9

_RID = re.compile(r"^(?P<order>.+):(?P<zone>[A-Za-z0-9_.-]+):(?P<n>[1-9][0-9]*)$")


def parse_rid(rid):
    m = _RID.match(rid or "") if isinstance(rid, str) else None
    return (m["order"], m["zone"], int(m["n"])) if m else None


class ZoneAuthority:
    def __init__(self, zone_set_id, zones, agvs, approach=None, now=0.0):
        """zones: {zoneId: kind}; agvs: the AGV serial numbers this station serves;
        approach(agv, zone_id, state) -> MAIN or BRANCH (default MAIN)."""
        self.zone_set_id = zone_set_id
        self.zones = dict(zones)
        self.agvs = list(agvs)
        self.approach = approach or (lambda agv, zone, state: MAIN)
        self.holders = {}  # zone -> {"agv","rid","since","link_ok","unconfirmed","revoked","revoked_offline"}
        self.waiting = {}  # rid -> {"agv","zone","first_seen","approach"}
        self.last = {}  # agv -> {"header","t","listed":{rid: status},"order","last_node"}
        self._sent = {}  # rid -> (grantType, t)
        self.critical = ""  # 13.9: two AGVs list GRANTED for one zone: grant and send nothing
        self.events = []  # (level, text) for the station log; the caller drains it
        self._revoked_pending = {}  # rid -> agv: revoked while offline, REVOKED sent once it is heard
        self._start = now
        self.starting = True

    # ------------------------------------------------------------------ persistence (13.9)
    def to_dict(self):
        return {
            "zone_set_id": self.zone_set_id,
            "holders": {
                z: {
                    "agv": h["agv"],
                    "rid": h["rid"],
                    "unconfirmed": h["unconfirmed"],
                    "revoked": h["revoked"],
                }
                for z, h in self.holders.items()
            },
            "critical": self.critical,
        }

    @classmethod
    def from_dict(cls, doc, zones, agvs, approach=None, now=0.0):
        za = cls(doc.get("zone_set_id"), zones, agvs, approach, now)
        for z, h in (doc.get("holders") or {}).items():
            if z in za.zones:
                # After a restart the link to the holder is not known to be unbroken: a release is
                # confirmed only by the AGV listing the entry as GRANTED again first (13.9).
                za.holders[z] = {
                    "agv": h["agv"],
                    "rid": h["rid"],
                    "since": now,
                    "link_ok": False,
                    "unconfirmed": bool(h.get("unconfirmed")),
                    "revoked": bool(h.get("revoked")),
                    "revoked_offline": False,
                    "restored": True,
                }
        za.critical = doc.get("critical", "")
        return za

    # ------------------------------------------------------------------ inputs
    def station_reconnected(self):
        """13.5 rule 1."""
        for z, h in self.holders.items():
            if h["link_ok"]:
                h["link_ok"] = False
                self.events.append(("warn", f"{z}: link to {h['agv']} broken (station reconnected)"))

    def on_state(self, agv, state, now):
        if agv not in self.agvs:
            return []
        prev = self.last.get(agv)
        header = state.get("headerId")
        if prev is not None:
            restart = isinstance(header, int) and isinstance(prev["header"], int) and header <= prev["header"]
            gap = now - prev["t"] > LINK_GAP_S
            if restart or gap:
                for z, h in self.holders.items():
                    if h["agv"] == agv and h["link_ok"]:
                        h["link_ok"] = False
                        why = (
                            "headerId went back (restart)"
                            if restart
                            else f"no state for {now - prev['t']:.0f} s"
                        )
                        self.events.append(("warn", f"{z}: link to {agv} broken ({why})"))
        if "zoneRequests" not in state:
            # Not zone-capable (13.10): it never asks, so it never waits; it holds nothing.
            self.last[agv] = {
                "header": header,
                "t": now,
                "listed": {},
                "order": state.get("orderId", ""),
                "last_node": state.get("lastNodeId", ""),
                "state": state,
            }
            return self._arbitrate(now)
        listed = {}
        for r in state.get("zoneRequests") or []:
            if isinstance(r, dict) and isinstance(r.get("requestId"), str):
                listed[r["requestId"]] = (r.get("requestStatus"), r.get("zoneId"), r.get("zoneSetId"))
        self.last[agv] = {
            "header": header,
            "t": now,
            "listed": listed,
            "order": state.get("orderId", ""),
            "last_node": state.get("lastNodeId", ""),
            "state": state,
        }
        out = []
        self._startup_check(agv, listed, now)
        # Releases.
        for z, h in list(self.holders.items()):
            if h["agv"] != agv:
                continue
            entry = listed.get(h["rid"])
            if entry is not None and entry[0] == GRANTED:
                if h.get("restored"):
                    h["restored"] = False  # listed again after our restart: the link is good from here
                    h["link_ok"] = True
                    h["unconfirmed"] = False
                continue
            if entry is not None and entry[0] == REVOKED and h["revoked"]:
                self._free(z, f"{agv} acknowledged REVOKED")
                continue
            if entry is None:
                if h["revoked"]:
                    self._free(z, f"{agv} dropped the revoked request")
                elif h["link_ok"]:
                    self._free(z, f"released by {agv}")
                elif not h["unconfirmed"]:
                    h["unconfirmed"] = True
                    self.events.append(
                        (
                            "warn",
                            f"{z}: {agv} no longer lists {h['rid']} but the link was broken: "
                            "release unconfirmed, an operator must clear it",
                        )
                    )
        # Requests.
        for rid, (status, zone_id, zset) in listed.items():
            p = parse_rid(rid)
            if status != REQUESTED:
                continue
            if p is None or zone_id not in self.zones or zset != self.zone_set_id or p[1] != zone_id:
                out += self._send(agv, rid, REJECTED, now)
                continue
            held = self.holders.get(zone_id)
            if held and held["rid"] == rid:
                out += self._send(agv, rid, GRANTED, now)  # granted, not yet heard: resend
                continue
            if rid not in self.waiting:
                self.waiting[rid] = {
                    "agv": agv,
                    "zone": zone_id,
                    "first_seen": now,
                    "approach": self.approach(agv, zone_id, state),
                }
        for rid in [
            r for r, w in self.waiting.items() if w["agv"] == agv and listed.get(r, (None,))[0] != REQUESTED
        ]:
            del self.waiting[rid]  # withdrawn, or a status we do not wait on
        # Revoked but still listed GRANTED: resend REVOKED.
        for h in self.holders.values():
            if h["agv"] == agv and h["revoked"] and listed.get(h["rid"], (None,))[0] == GRANTED:
                out += self._send(agv, h["rid"], REVOKED, now)
        return out + self._arbitrate(now)

    def tick(self, now):
        if self.starting and now - self._start >= STARTUP_WAIT_S:
            self.starting = False
            self.events.append(("info", "start-up wait over: granting"))
        return self._arbitrate(now)

    # ------------------------------------------------------------------ operator (13.8)
    def operator_clear(self, zone, now):
        h = self.holders.get(zone)
        if not h:
            return False, f"{zone} is not held"
        if not h["unconfirmed"]:
            return False, f"{zone}: the holder {h['agv']} still holds it; use Revoke"
        self._free(zone, "cleared by the operator (checked on the floor)")
        return True, f"{zone} cleared"

    def operator_revoke(self, zone, now):
        h = self.holders.get(zone)
        if not h:
            return False, f"{zone} is not held"
        last = self.last.get(h["agv"])
        quiet = now - last["t"] if last else float("inf")
        listed = last["listed"].get(h["rid"], (None,))[0] if last else None
        if listed != GRANTED and quiet <= LINK_GAP_S and not h.get("restored"):
            return False, f"{zone}: {h['agv']} is online and does not list it GRANTED; nothing to revoke"
        if quiet > OFFLINE_REVOKE_S:
            self._free(zone, f"revoked from {h['agv']}, offline for {quiet:.0f} s (checked on the floor)")
            self._sent.pop(h["rid"], None)
            self._revoked_pending[h["rid"]] = h["agv"]
            return True, f"{zone} free; REVOKED will be sent to {h['agv']} when it is heard again"
        if quiet > GRANT_FRESH_S:
            return (
                False,
                f"{zone}: {h['agv']} offline for {quiet:.0f} s; "
                f"revoke allowed after {OFFLINE_REVOKE_S:.0f} s",
            )
        h["revoked"] = True
        self.events.append(("warn", f"{zone}: REVOKED to {h['agv']} by the operator (checked on the floor)"))
        return True, f"{zone}: REVOKED sent to {h['agv']}; free when it drops the request"

    def operator_resolve(self, now):
        if not self.critical:
            return False, "no conflict to resolve"
        self.events.append(("warn", f"conflict resolved by the operator: {self.critical}"))
        self.critical = ""
        return True, "resolved"

    # ------------------------------------------------------------------ status
    def status(self, now):
        def age(agv):
            last = self.last.get(agv)
            return None if last is None else round(now - last["t"], 1)

        return {
            "zone_set_id": self.zone_set_id,
            "starting": self.starting,
            "critical": self.critical,
            "zones": {
                z: (
                    {
                        "holder": h["agv"],
                        "rid": h["rid"],
                        "held_s": round(now - h["since"], 1),
                        "unconfirmed": h["unconfirmed"],
                        "revoked": h["revoked"],
                    }
                    if (h := self.holders.get(z))
                    else None
                )
                for z in self.zones
            },
            "waiting": [
                {
                    "rid": r,
                    **{k: w[k] for k in ("agv", "zone", "approach")},
                    "waited_s": round(now - w["first_seen"], 1),
                }
                for r, w in sorted(self.waiting.items(), key=lambda kv: kv[1]["first_seen"])
            ],
            "agvs": {
                a: {
                    "last_state_s": age(a),
                    "order": (self.last.get(a) or {}).get("order", ""),
                    "last_node": (self.last.get(a) or {}).get("last_node", ""),
                }
                for a in self.agvs
            },
            "deadlock": self.deadlock(),
        }

    def deadlock(self):
        """A cycle of AGVs each waiting for a zone the next one holds, or []."""
        waits = {}
        for w in self.waiting.values():
            h = self.holders.get(w["zone"])
            if h and h["agv"] != w["agv"]:
                waits.setdefault(w["agv"], set()).add(h["agv"])
        for start in waits:
            path, cur, seen = [start], start, {start}
            while True:
                nxt = sorted(waits.get(cur, ()))
                if not nxt:
                    break
                cur = nxt[0]
                if cur in seen:
                    return path[path.index(cur) :] + [cur]
                path.append(cur)
                seen.add(cur)
        return []

    # ------------------------------------------------------------------ internals
    def _startup_check(self, agv, listed, now):
        for rid, (status, zone_id, _zset) in listed.items():
            if status != GRANTED or zone_id not in self.zones:
                continue
            h = self.holders.get(zone_id)
            if h is None:
                # Restart of the station without a file, or a grant it never sent: adopt it, link unknown.
                self.holders[zone_id] = {
                    "agv": agv,
                    "rid": rid,
                    "since": now,
                    "link_ok": True,
                    "unconfirmed": False,
                    "revoked": False,
                    "revoked_offline": False,
                }
                self.events.append(("warn", f"{zone_id}: {agv} lists {rid} GRANTED: taken as the holder"))
            elif h["agv"] != agv:
                text = f"{zone_id}: {h['agv']} and {agv} both list GRANTED"
                if self.critical != text:
                    self.critical = text
                    self.events.append(
                        (
                            "critical",
                            text + ": nothing is granted or sent until an operator "
                            "checks the floor and resolves it",
                        )
                    )

    def _free(self, zone, why):
        h = self.holders.pop(zone, None)
        if h:
            self.events.append(("info", f"{zone} free: {why}"))

    def _quiet(self, agv, now):
        last = self.last.get(agv)
        return float("inf") if last is None else now - last["t"]

    def _fresh(self, agv, now):
        last = self.last.get(agv)
        return last is not None and now - last["t"] <= GRANT_FRESH_S

    def _send(self, agv, rid, grant, now):
        if self.critical:
            return []
        prev = self._sent.get(rid)
        if prev and prev[0] == grant and now - prev[1] < RESEND_S:
            return []
        self._sent[rid] = (grant, now)
        return [(agv, rid, grant)]

    def _earlier_open(self, rid, agv):
        """True if `agv` still waits for a zone it asked for before `rid` on the same order."""
        p = parse_rid(rid)
        if p is None:
            return False
        for other, w in self.waiting.items():
            q = parse_rid(other)
            if other != rid and w["agv"] == agv and q is not None and q[0] == p[0] and q[2] < p[2]:
                return True
        return False

    def _arbitrate(self, now):
        out = []
        pending = self._revoked_pending
        for rid, agv in list(pending.items()):
            if self._fresh(agv, now):
                last = self.last[agv]
                if rid in last["listed"]:
                    out += self._send(agv, rid, REVOKED, now)
                else:
                    del pending[rid]
        if self.critical or self.starting:
            return out
        # Grant in route order (found 2026-12-21 by fleet/live_sim): an AGV is granted a zone only once it
        # holds every zone it asked for earlier on the same order (a lower n in the requestId). Without
        # this, an AGV behind could take the next zone (M-UP_A) while the AGV ahead stood in the zone
        # before it (XJ1) waiting for that next zone: each waited for the other.
        granted = True
        while granted:
            granted = False
            by_zone = {}
            for rid, w in self.waiting.items():
                by_zone.setdefault(w["zone"], []).append((rid, w))
            for zone, reqs in sorted(by_zone.items()):
                if zone in self.holders:
                    continue
                # The turn goes to the best request by priority, then first asked. If that AGV has gone quiet
                # for a few seconds (a Wi-Fi drop) the zone waits for it rather than going to the next one:
                # the next one is often right behind it on the same lane and, holding the zone, would block
                # it for good (found 2026-12-21 by fleet/live_sim). Only an AGV quiet for LINK_GAP_S loses
                # its turn.
                ready = sorted(
                    (
                        (rid, w)
                        for rid, w in reqs
                        if self._quiet(w["agv"], now) <= LINK_GAP_S
                        and not any(h["agv"] == w["agv"] and h["rid"] == rid for h in self.holders.values())
                        and not self._earlier_open(rid, w["agv"])
                    ),
                    key=lambda rw: (rw[1]["approach"] != MAIN, rw[1]["first_seen"], rw[1]["agv"]),
                )
                if ready and self._fresh(ready[0][1]["agv"], now):
                    rid, w = ready[0]
                    self.holders[zone] = {
                        "agv": w["agv"],
                        "rid": rid,
                        "since": now,
                        "link_ok": True,
                        "unconfirmed": False,
                        "revoked": False,
                        "revoked_offline": False,
                    }
                    del self.waiting[rid]
                    self.events.append(("info", f"{zone} GRANTED to {w['agv']} ({w['approach']} line)"))
                    out += self._send(w["agv"], rid, GRANTED, now)
                    granted = True
        for rid, w in list(self.waiting.items()):
            if self._fresh(w["agv"], now):
                out += self._send(w["agv"], rid, QUEUED, now)
        return out
