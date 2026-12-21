"""Virtual Goodyear AGVs that talk VDA 5050 3.0 over MQTT to the real main station (fleet/station.py).

Each virtual AGV has its own MQTT session, exactly like a vehicle: it publishes `connection` (ONLINE,
retained, with a CONNECTIONBROKEN last will) and `state`, and takes `order` and `responses` from the
station. Nothing is shared with the station except MQTT, so the station runs unchanged.

What a virtual AGV does is what fleet/zone_sim.py models (same step function): it asks for RELEASE zones
`lead` metres ahead, stops at a zone edge until GRANTED, drops the request when its tail is out, and keeps
1 m from the train ahead (the scanner). The three AGVs share one floor, so the scanner check sees the
others; nothing else is shared between them.

The job at a line is the Goodyear workflow: the AGV stops at the dock, the trolley is unhitched, the
operator hitches the next one and presses Start. With `operator=(lo, hi)` the operator takes a random
time in that range (seconds, unhitch + hitch + Start); with `operator=None` the AGV waits until
press_start() (the Start button on the live simulation's floor page).

Run by fleet/live_sim.py; see there.
"""

from __future__ import annotations

import collections
import datetime
import json
import math
import random
import threading

from fleet import goodyear as gy
from fleet import layout as lay
from fleet import zone_sim as zs
from fleet.zone_authority import GRANTED

REQUESTED, REVOKED = "REQUESTED", "REVOKED"
ERROR_HOLD_S = 30.0  # how long an order error stays in the state


def utc_now() -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


class VirtualAgv(zs.Agv):
    def __init__(self, name, s, fleet):
        super().__init__(name, s)
        self.fleet = fleet
        self.header = collections.defaultdict(int)
        self.pending = None  # (line, order_id) accepted, waiting to reach the front HOME slot
        self.errors = []  # [(error dict, until)]
        self.queued = set()  # requestIds the station answered QUEUED
        self.operator_due = None  # sim time the operator presses Start (auto mode)
        self.stop_since = None
        self.started_at = None
        self.last_pub = -1e9
        self.last_key = None
        self.link = None

    # ------------------------------------------------------------------ where it is
    def home_s(self):
        """Position in the HOME slots (home route coordinate), or None when out on a line."""
        if self.route.name == "home":
            return self.s
        off = self.route.length - self.fleet.home.length
        return self.s - off if self.s >= off - 1e-6 else None

    def pose(self):
        return lay.pose(self.route.name, self.s)

    # ------------------------------------------------------------------ from the station
    def on_order(self, doc, now):
        oid = doc.get("orderId", "")
        if oid in (self.order_id, (self.pending or ("", ""))[1]):
            return  # the same order again: nothing to do
        nodes = [n.get("nodeId") for n in doc.get("nodes") or []]
        line = next((ln for ln in gy.LINES if len(nodes) > 1 and nodes[1] == gy.dock_node(ln)), None)
        if doc.get("orderUpdateId", 0) != 0:
            return self._refuse(oid, "orderUpdateId != 0 is not supported", now)
        if line is None or nodes != [gy.HOME_NODE, gy.dock_node(line), gy.PAINT_NODE, gy.HOME_NODE]:
            return self._refuse(oid, f"not a Goodyear job shape: {nodes}", now)
        if self.line or self.pending:
            return self._refuse(oid, "already on a job", now)
        me = self.home_s()
        ahead = [
            b
            for b in self.fleet.agvs
            if b is not self
            and not b.line
            and not b.pending
            and b.home_s() is not None
            and me is not None
            and b.home_s() > me + 0.1
        ]
        if me is None or ahead:
            return self._refuse(
                oid, f"not at the front of HOME ({', '.join(b.name for b in ahead)} ahead)", now
            )
        self.pending = (line, oid)
        self.order_id = oid
        self.remaining = [gy.dock_node(line), gy.PAINT_NODE, gy.HOME_NODE]
        self.last_node = gy.HOME_NODE
        self.fleet.note(f"{self.name}: order {oid} accepted ({line})")
        self.last_key = None

    def _refuse(self, oid, why, now):
        self.errors.append(
            (
                {
                    "errorType": "orderError",
                    "errorLevel": "WARNING",
                    "errorDescription": why,
                    "errorReferences": [{"referenceKey": "orderId", "referenceValue": oid}],
                },
                now + ERROR_HOLD_S,
            )
        )
        self.fleet.note(f"{self.name}: order {oid} refused: {why}")
        self.last_key = None

    def on_responses(self, doc):
        for row in doc.get("responses") or []:
            rid, grant = row.get("requestId"), row.get("grantType")
            if rid not in self.entries:
                continue
            st = self.entries[rid]
            if grant == "QUEUED" and st == REQUESTED:
                self.queued.add(rid)
            elif grant == "GRANTED" and st == REQUESTED:
                self.entries[rid] = GRANTED
                self.queued.discard(rid)
                self.last_key = None
            elif grant == "REJECTED" and st == REQUESTED:
                if not any(e["errorType"] == "ZONE_REQUEST_REJECTED" for e, _ in self.errors):
                    self.errors.append(
                        (
                            {
                                "errorType": "ZONE_REQUEST_REJECTED",
                                "errorLevel": "WARNING",
                                "errorDescription": rid,
                                "errorReferences": [],
                            },
                            math.inf,
                        )
                    )
                    self.fleet.note(f"{self.name}: zone request {rid} REJECTED, holding")
            elif grant == "REVOKED" and st != REVOKED:
                c = next((c for c in self.crossings if c["rid"] == rid), None)
                inside = c is not None and self.s > c["S_in"] and self.s - self.train < c["S_out"]
                if inside:
                    self.entries[rid] = REVOKED
                    self.fleet.note(f"{self.name}: zone {rid} REVOKED while inside")
                else:
                    self.entries.pop(rid, None)
                    if c is not None:
                        c["rid"] = None  # asks again with a new requestId
                    self.fleet.note(f"{self.name}: zone {rid} revoked before entering, asking again")
                self.last_key = None

    # ------------------------------------------------------------------ the floor
    def tick(self, now, dt):
        if self.pending and self.home_s() is not None and self.home_s() >= self.fleet.home.length - 0.05:
            line, oid = self.pending
            self.pending = None
            self.start(line, oid, self.fleet.routes)
            self.started_at = now
        was = self.dwell > 0
        moved = zs.step_agv(
            self,
            self.fleet.agvs,
            self.fleet.home,
            self.fleet.home_start,
            dt,
            self.fleet.v,
            self.fleet.durations,
        )
        if self.dwell > 0 and not was:  # arrived at a stop: the node is reached now (VDA 5050)
            self.stop_since = now
            if self.stop_label == "swap":
                self.last_node = gy.dock_node(self.line)
                self.remaining = [gy.PAINT_NODE, gy.HOME_NODE]
                if math.isfinite(self.dwell):
                    self.operator_due = now + self.dwell
            elif self.stop_label == "paint":
                self.last_node = gy.PAINT_NODE
                self.remaining = [gy.HOME_NODE]
            self.last_key = None
        elif self.dwell <= 0 and was:
            self.stop_since = self.operator_due = None
            self.last_key = None
        self.errors = [(e, t) for e, t in self.errors if t > now]
        return moved

    def press_start(self):
        """The Start button at the dock (after the operator hitched the trolley)."""
        if self.dwell > 0 and self.stop_label == "swap":
            self.dwell = 1e-6
            return True
        return False

    # ------------------------------------------------------------------ to the station
    def vda_state(self, now):
        st = self.state(self._next("state"))
        x, y, th = self.pose()
        info = []
        if self.dwell > 0 and self.stop_label == "swap":
            if self.operator_due is not None:
                txt = f"waiting for the operator: hitch + Start in {max(0, self.operator_due - now):.0f} s"
            else:
                txt = "waiting for the operator: hitch the trolley and press Start"
            info.append({"infoType": "WAITING_FOR_START", "infoLevel": "INFO", "infoDescription": txt})
        elif self.status == "gate":
            q = any(r in self.queued for r in self.entries)
            info.append(
                {
                    "infoType": "ZONE_WAIT",
                    "infoLevel": "INFO",
                    "infoDescription": "waiting at a zone edge" + (" (queued)" if q else ""),
                }
            )
        acts = []
        if self.line:
            done = {"hook": 0, "swap": 1, "paint": 2}
            k = (3 - len(self.stops)) if self.dwell <= 0 else done.get(self.stop_label, 0)
            for i, act in enumerate(("hookLorry", "swapLorry", "dropLorry")):
                status = "FINISHED" if i < k else "RUNNING" if i == k and self.dwell > 0 else "WAITING"
                acts.append({"actionId": f"{self.order_id}:{act}", "actionType": act, "actionStatus": status})
        st.update(
            {
                "timestamp": utc_now(),
                "version": "3.0.0",
                "manufacturer": self.fleet.man,
                "serialNumber": self.name,
                "orderUpdateId": 0,
                "lastNodeSequenceId": {
                    gy.HOME_NODE: 0 if self.remaining and len(self.remaining) == 3 else 6,
                    gy.PAINT_NODE: 4,
                }.get(self.last_node, 2),
                "edgeStates": [],
                "actionStates": acts,
                "paused": False,
                "newBaseRequest": False,
                "batteryState": {"batteryCharge": 80.0, "charging": False},
                "safetyState": {"eStop": "NONE", "fieldViolation": self.status in ("follow", "queue")},
                "errors": [e for e, _ in self.errors],
                "information": info,
                "loads": [{"loadId": "lorry", "loadType": "LORRY"}] if self.lorry else [],
                "agvPosition": {
                    "x": round(x, 3),
                    "y": round(y, 3),
                    "theta": round(th, 3),
                    "mapId": lay.LAYOUT_MAP_ID,
                    "positionInitialized": True,
                },
                "velocity": {"vx": self.fleet.v if self.moving else 0.0, "vy": 0.0, "omega": 0.0},
            }
        )
        return st

    def _next(self, topic):
        self.header[topic] += 1
        return self.header[topic]

    def maybe_publish(self, now, every=1.0):
        key = (
            self.order_id,
            self.last_node,
            tuple(self.remaining),
            self.moving,
            self.status,
            tuple(sorted(self.entries.items())),
            len(self.errors),
        )
        if key != self.last_key or now - self.last_pub >= every:
            if self.link is not None:
                self.link.publish(self.topic("state"), self.vda_state(now))
            self.last_pub, self.last_key = now, key

    def topic(self, name):
        return f"vda5050/v3/{self.fleet.man}/{self.name}/{name}"


class VirtualFleet:
    """Three virtual AGVs on one floor. `operator`: (lo, hi) seconds or None for the Start button."""

    def __init__(self, n=3, v=0.7, operator=(45.0, 180.0), hook=30.0, paint=20.0, seed=1, man="gvi"):
        self.v, self.man, self.operator = v, man, operator
        self.rnd = random.Random(seed)
        self.routes = {line: gy.route(line) for line in gy.LINES}
        self.home = gy.home_route()
        self.home_start = zs.home_starts(self.routes)
        self.durations = {"hook": hook, "paint": paint, "swap": self._swap_time}
        self.agvs = []
        s = self.home.length
        for k in range(n):
            self.agvs.append(VirtualAgv(f"agv{k + 1}", s, self))
            s -= gy.BARE + zs.GAP + 0.2
        self.by = {a.name: a for a in self.agvs}
        self.inbox = collections.deque()
        self.log = collections.deque(maxlen=200)
        self.violations = []
        self.now = 0.0
        self.lock = threading.Lock()

    def _swap_time(self, _a):
        if self.operator is None:
            return math.inf
        return self.rnd.uniform(*self.operator)

    def note(self, text):
        self.log.append(f"{self.now / 3600:5.2f} h  {text}")

    def handle(self, serial, name, payload, now):
        a = self.by.get(serial)
        if a is None:
            return
        try:
            doc = json.loads(payload)
        except ValueError:
            return
        if name == "order":
            a.on_order(doc, now)
        elif name == "responses":
            a.on_responses(doc)
        elif name == "instantActions":
            self.note(
                f"{serial}: instant actions not simulated: "
                f"{[x.get('actionType') for x in doc.get('actions') or []]}"
            )

    def step(self, dt):
        """Advance the floor by dt simulated seconds (the caller holds self.lock)."""
        while self.inbox:
            serial, name, payload = self.inbox.popleft()
            self.handle(serial, name, payload, self.now)
        for a in self.agvs:
            a.tick(self.now, dt)
        zs._check(self.agvs, self.home, self.now, self.violations)
        for a in self.agvs:
            a.maybe_publish(self.now)
        self.now += dt


class PahoAgvLink:
    """One MQTT session per virtual AGV, like a vehicle's own link."""

    def __init__(self, agv, fleet, host, port):
        import paho.mqtt.client as mqtt  # noqa: PLC0415

        self.agv = agv
        self.c = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"virtual-{agv.name}",
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        self.conn_topic = agv.topic("connection")
        self.c.will_set(self.conn_topic, json.dumps(self._conn("CONNECTIONBROKEN")), qos=1, retain=True)
        subs = [(agv.topic(n), 0) for n in ("order", "instantActions", "responses")]

        def on_connect(_c, _u, _f, rc, _p=None):
            if getattr(rc, "is_failure", False):
                return
            self.c.subscribe(subs)
            self.c.publish(self.conn_topic, json.dumps(self._conn("ONLINE")), qos=1, retain=True)

        def on_message(_c, _u, msg):
            name = msg.topic.rsplit("/", 1)[-1]
            fleet.inbox.append((agv.name, name, bytes(msg.payload)))

        self.c.on_connect, self.c.on_message = on_connect, on_message
        self.c.reconnect_delay_set(1, 5)
        self.c.connect_async(host, port, keepalive=15)
        self.c.loop_start()

    def _conn(self, state):
        a = self.agv
        return {
            "headerId": a._next("connection"),
            "timestamp": utc_now(),
            "version": "3.0.0",
            "manufacturer": a.fleet.man,
            "serialNumber": a.name,
            "connectionState": state,
        }

    def publish(self, topic, body):
        self.c.publish(topic, json.dumps(body), qos=0)

    def stop(self):
        self.c.publish(self.conn_topic, json.dumps(self._conn("OFFLINE")), qos=1, retain=True)
        self.c.loop_stop()
        self.c.disconnect()
