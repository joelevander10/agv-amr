"""
core/vda5050.py — VDA 5050 2.0.0 interface (AGV side) for AGV KIM2A
======================================================================
Lets a fleet manager (master control) drive this AGV over MQTT, the VDA 5050
way. Topics: <INTERFACE_NAME>/v2/<MANUFACTURER>/<SERIAL_NUMBER>/<topic>

  order          (in)  route as nodes + edges          -> line / station + AUTO start
  instantActions (in)  startPause, stopPause, cancelOrder, stateRequest, factsheetRequest
  state          (out) on every change and every STATE_PERIOD_S
  connection     (out) ONLINE / OFFLINE / CONNECTIONBROKEN (retained, MQTT last will)
  factsheet      (out) what this AGV is and can do (retained)

How a tape AGV maps onto VDA 5050
---------------------------------
* nodes = RFID tags (nodeId "00C1", or "0x00C1"); edges = the tape between them.
  Each tag read marks the matching node as passed (nodeStates shrink).
* The order's line / station: the first node that names a line - profile
  vda5050.NODE_TARGETS {"00E1": "point_1"} (branch wait tags), a target name
  ("point_1"), its line name (CABANG_NAMES); else a NODE_TARGETS "main" node
  (main-line wait tag 01E1) = main loop; else the first tag whose sequence
  has "requires_target" (00AA / 00C1 -> point_1). No such node = main loop.
  An order update keeps the line.
* Accepting an order selects that line (like HOME). The operator then presses
  START on the AGV (vda5050.START_ON_ORDER false, AGV1); the state reports
  "waitingForStart" and HOME shows PRESS START. With START_ON_ORDER true the
  order presses START itself. The order is finished when the trip ends at
  the homepost (AUTO back to ARMED).
* startPause / stopPause hold AUTO on the spot (brakes on), the AGV stays
  RUNNING; a RESET on the AGV also ends the pause. cancelOrder ends AUTO
  (brake, back to ARMED). Nothing here can clear an emergency stop or a
  system error, and MANUAL / EMERGENCY refuse orders.
* No node / edge actions (pick, drop ...): they are reported FAILED.
* Traffic control: the AGV drives only up to the last RELEASED node (base).
  Reading that tag while later nodes are not released (horizon) -> soft stop
  (DECEL_RATE), brakes on, still RUNNING; state: driving false,
  newBaseRequest true, info "waitingForRelease". An order update (same
  orderId, higher orderUpdateId, starting at that last released node)
  releasing more nodes -> drives on by itself, no START. Reading a node that
  is NOT released (wait tag missed) -> hard stop + error nodeNotReleased.
  A lost broker keeps it waiting. Put a wait tag (unique ID, double tag, a
  SLOW tag before it) before every merge / crossing: README 11b.
"""

import asyncio
import datetime
import json
import logging
import time

import config

logger = logging.getLogger(__name__)

VERSION = "2.0.0"
MAJOR = "v2"


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def norm_tag(node_id) -> str:
    """'00c1' / '0x00C1' / 'c1' -> '00C1'; any other text -> upper-case as is."""
    s = str(node_id).strip().upper()
    h = s[2:] if s.startswith("0X") else s
    if h and len(h) <= 4 and all(c in "0123456789ABCDEF" for c in h):
        return h.zfill(4)
    return s


def tag_targets_from_sequences():
    """tag -> fork target, from rfid triggers with "requires_target"."""
    out = {}
    for seq in config.SEQUENCES:
        trg = seq.get("trigger", {})
        if trg.get("type") == "rfid" and trg.get("requires_target"):
            out.setdefault(norm_tag(trg["rfid_tag"]), trg["requires_target"])
    return out


class Vda5050Agv:
    """The AGV side. run() is an asyncio task; paho-mqtt runs its own thread."""

    def __init__(self, state, mqtt_module=None):
        self.state = state
        self.base = (f"{config.VDA_INTERFACE_NAME}/{MAJOR}/{config.VDA_MANUFACTURER}/"
                     f"{config.VDA_SERIAL_NUMBER}")
        self._mqtt = mqtt_module
        self.client = None
        self.connected = False
        self.headers = {}
        self.inbox = None
        # order
        self.order_id = ""
        self.order_update_id = 0
        self.nodes = []            # remaining nodeStates (dicts)
        self.edges = []            # remaining edgeStates
        self.target = None         # fork target of the order
        self.order_active = False  # an order is being executed (not finished / cancelled)
        self.start_deadline = None  # START pressed for this order: must be RUNNING by then
        self.action_states = []    # dicts: actionId, actionType, actionStatus, resultDescription
        self.errors = []           # order / action errors (cleared by the next accepted order)
        self.last_node_id = ""
        self.last_node_seq = 0
        self.base_end = ("", 0)     # last released node of the order (nodeId, sequenceId)
        self._overrun = False       # read a node that was not released (wait tag missed)
        self._hold_logged = None
        self._rfid_seen = 0
        self._last_mode = None
        self._cancel_action = None
        self._state_sig = None
        self._last_state_t = 0.0
        self._dirty = True
        self._targets = None

    # ── helpers ──────────────────────────────────────────────────────────────
    def topic(self, name):
        return f"{self.base}/{name}"

    def _header(self, topic):
        self.headers[topic] = self.headers.get(topic, -1) + 1
        return {"headerId": self.headers[topic], "timestamp": _now_iso(), "version": VERSION,
                "manufacturer": config.VDA_MANUFACTURER, "serialNumber": config.VDA_SERIAL_NUMBER}

    def _publish(self, name, body, retain=False, qos=0):
        if self.client is None:
            return
        msg = {**self._header(name), **body}
        self.client.publish(self.topic(name), json.dumps(msg), qos=qos, retain=retain)

    def _error(self, etype, desc, level="WARNING", refs=None):
        e = {"errorType": etype, "errorLevel": level, "errorDescription": desc,
             "errorReferences": [{"referenceKey": k, "referenceValue": str(v)} for k, v in (refs or {}).items()]}
        self.errors.append(e)
        self.errors = self.errors[-10:]
        logger.warning("[VDA5050] %s: %s", etype, desc)
        self._dirty = True

    def _target_of(self, node_id, explicit=None):
        """Line of a node. explicit True: only point_n / line names /
        NODE_TARGETS (may be "main"); False: only fork / C-tags of the
        sequences; None: either (explicit first)."""
        if self._targets is None:
            e = {}
            for tgt in (f"point_{i}" for i in range(1, config.CABANG_COUNT + 1)):
                e[tgt.upper()] = tgt
            for tgt, name in config.CABANG_NAMES.items():
                e.setdefault(str(name).upper(), tgt)
            for k, v in config.VDA_NODE_TARGETS.items():
                e[norm_tag(k)] = v
            self._targets = (e, {norm_tag(k): v for k, v in tag_targets_from_sequences().items()})
        k = norm_tag(node_id)
        e, tags = self._targets
        if explicit is True:
            return e.get(k)
        if explicit is False:
            return tags.get(k)
        return e.get(k) or tags.get(k)

    def _line_of(self, nodes):
        """The order's line. 1) the first node that names a line explicitly
        (point_n, a line name, NODE_TARGETS - e.g. a branch wait tag 00E1 ->
        point_1); 2) else a NODE_TARGETS "main" node (main-line wait tag
        01E1) = main loop; 3) else the first fork / C-tag (00AA, 00C1 ...).
        Fork / C-tags lie on the main line and are passed by every AGV, so in
        a traffic route the explicit nodes decide."""
        main = False
        for n in nodes:
            t = self._target_of(n["nodeId"], explicit=True)
            if t == "main":
                main = True
            elif t:
                return t
        if main:
            return None
        for n in nodes:
            t = self._target_of(n["nodeId"], explicit=False)
            if t:
                return t
        return None

    # ── MQTT plumbing ────────────────────────────────────────────────────────
    def _make_client(self, loop):
        mqtt = self._mqtt
        if mqtt is None:
            import paho.mqtt.client as mqtt
        cid = f"{config.VDA_MANUFACTURER}_{config.VDA_SERIAL_NUMBER}"
        try:
            c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
        except (AttributeError, TypeError):
            c = mqtt.Client(client_id=cid)              # paho-mqtt 1.x
        will = {**self._header("connection"), "connectionState": "CONNECTIONBROKEN"}
        c.will_set(self.topic("connection"), json.dumps(will), qos=1, retain=True)
        c.reconnect_delay_set(min_delay=1, max_delay=10)

        def on_connect(client, userdata, flags, rc, *a):
            ok = (rc == 0) if isinstance(rc, int) else not getattr(rc, "is_failure", False)
            loop.call_soon_threadsafe(self.inbox.put_nowait, ("_connect", ok))

        def on_disconnect(client, userdata, *a):
            loop.call_soon_threadsafe(self.inbox.put_nowait, ("_disconnect", None))

        def on_message(client, userdata, m):
            loop.call_soon_threadsafe(self.inbox.put_nowait, (m.topic, m.payload))
        c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_message
        return c

    async def run(self):
        loop = asyncio.get_running_loop()
        self.inbox = asyncio.Queue()
        self.client = self._make_client(loop)
        logger.info("[VDA5050] AGV %s, broker %s:%d (VDA 5050 %s)", self.base, config.VDA_BROKER_HOST,
                    config.VDA_BROKER_PORT, VERSION)
        self.client.connect_async(config.VDA_BROKER_HOST, config.VDA_BROKER_PORT, keepalive=30)
        self.client.loop_start()
        warned = False
        try:
            while True:
                try:
                    item = await asyncio.wait_for(self.inbox.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    item = None
                while item is not None:
                    kind, data = item
                    if kind == "_connect":
                        if data:
                            self._on_connected()
                            warned = False
                        elif not warned:
                            logger.warning("[VDA5050] broker %s:%d refused the connection", config.VDA_BROKER_HOST,
                                           config.VDA_BROKER_PORT)
                            warned = True
                    elif kind == "_disconnect":
                        if self.connected:
                            logger.warning("[VDA5050] lost the broker - reconnecting")
                        self.connected = False
                    else:
                        self._on_message(kind, data)
                    item = self.inbox.get_nowait() if not self.inbox.empty() else None
                self._follow_agv()
                self._traffic()
                self._maybe_publish_state()
                self._status_for_hmi()
        finally:
            try:
                self._publish("connection", {"connectionState": "OFFLINE"}, retain=True, qos=1)
                self.client.disconnect()
                self.client.loop_stop()
            except Exception:
                pass

    def _on_connected(self):
        self.connected = True
        logger.info("[VDA5050] connected to the broker, listening on %s/order and /instantActions", self.base)
        self.client.subscribe(self.topic("order"), qos=0)
        self.client.subscribe(self.topic("instantActions"), qos=0)
        self._publish("connection", {"connectionState": "ONLINE"}, retain=True, qos=1)
        self._publish("factsheet", self.factsheet(), retain=True)
        self._dirty = True

    def _on_message(self, topic, payload):
        try:
            msg = json.loads(payload)
            if not isinstance(msg, dict):
                raise ValueError("not a JSON object")
        except Exception as e:
            self._error("validationError", f"{topic}: bad JSON ({e})")
            return
        if topic == self.topic("order"):
            self.on_order(msg)
        elif topic == self.topic("instantActions"):
            self.on_instant_actions(msg)

    # ── order ────────────────────────────────────────────────────────────────
    def on_order(self, msg):
        oid, upd = msg.get("orderId"), msg.get("orderUpdateId")
        nodes, edges = msg.get("nodes"), msg.get("edges", [])
        if not isinstance(oid, str) or not oid or not isinstance(upd, int) or not isinstance(nodes, list) \
                or not nodes or not isinstance(edges, list):
            self._error("validationError", "order needs orderId (text), orderUpdateId (number), nodes (list, "
                        "not empty) and edges (list)", refs={"orderId": oid})
            return
        if any(not isinstance(n, dict) or "nodeId" not in n or "sequenceId" not in n for n in nodes):
            self._error("validationError", "every node needs nodeId and sequenceId", refs={"orderId": oid})
            return
        mode = self.state.current_mode

        if oid == self.order_id and self.order_id:
            if upd < self.order_update_id:
                self._error("orderUpdateError", f"orderUpdateId {upd} is older than {self.order_update_id}",
                            refs={"orderId": oid, "orderUpdateId": upd})
                return
            if upd == self.order_update_id:
                self._dirty = True                   # same message again: just report the state
                return
            if not self.order_active:
                self._error("orderUpdateError", "order is already finished / cancelled",
                            refs={"orderId": oid, "orderUpdateId": upd})
                return
            self._take_order(msg, update=True)
            return

        if self.order_active:
            self._error("orderUpdateError", f"still executing order {self.order_id} - cancel it first",
                        refs={"orderId": oid})
            return
        if self.state.system_error or self.state.emergency_active or mode not in ("armed", "running"):
            self._error("orderError", f"AGV cannot take an order now (mode {mode}"
                        f"{', system error' if self.state.system_error else ''}) - needs AUTO (ARMED)",
                        refs={"orderId": oid})
            return
        if mode == "running":
            self._error("orderError", "AGV is already running AUTO (started on the AGV) - wait until it is "
                        "back at the homepost", refs={"orderId": oid})
            return
        self._take_order(msg, update=False)

    def _take_order(self, msg, update):
        nodes = sorted(msg["nodes"], key=lambda n: n["sequenceId"])
        edges = sorted(msg.get("edges", []), key=lambda e: e.get("sequenceId", 0))
        if update:
            # VDA 5050: an update starts at the last RELEASED node of the order
            # (the stitching node) and goes on from there.
            sid, sseq = self.base_end
            if nodes[0]["sequenceId"] != sseq or norm_tag(nodes[0]["nodeId"]) != norm_tag(sid):
                self._error("orderUpdateError", f"order update must start at the last released node {sid} "
                            f"(sequenceId {sseq}), not {nodes[0]['nodeId']} ({nodes[0]['sequenceId']})",
                            refs={"orderId": msg["orderId"], "orderUpdateId": msg["orderUpdateId"]})
                return
        # The line is chosen by the first order; an update keeps it (the AGV
        # may already be past the fork).
        target = self.target if update else self._line_of(nodes)
        self.order_id = msg["orderId"]
        self.order_update_id = msg["orderUpdateId"]
        if not update:
            self.errors = []
            self.action_states = [a for a in self.action_states if a.get("_instant")]
        for n in nodes:
            for a in n.get("actions", []) or []:
                self._unsupported(a, "node " + str(n["nodeId"]))
        for e in edges:
            for a in e.get("actions", []) or []:
                self._unsupported(a, "edge " + str(e.get("edgeId")))
        first = nodes[0]
        # last released node of the whole order = end of the base (the first
        # node is where the AGV stands: always counts as released)
        base_end = first
        for n in nodes[1:]:
            if not n.get("released", True):
                break
            base_end = n
        stitch_seq = first["sequenceId"]
        if not update:
            # The first node is where the AGV is now: reached when the order is taken.
            self.last_node_id = str(first["nodeId"])
            self.last_node_seq = first["sequenceId"]
            nodes = nodes[1:]
            keep_n, keep_e = [], []
        else:
            nodes = [n for n in nodes if n["sequenceId"] > self.last_node_seq]
            edges = [e for e in edges if e.get("sequenceId", 0) > self.last_node_seq]
            # nodes of the old base before the stitching node not passed yet stay
            keep_n = [n for n in self.nodes if n["sequenceId"] < stitch_seq]
            keep_e = [e for e in self.edges if e["sequenceId"] < stitch_seq]
        self.nodes = keep_n + [{"nodeId": str(n["nodeId"]), "sequenceId": n["sequenceId"],
                                "released": bool(n.get("released", True))} for n in nodes]
        self.edges = keep_e + [{"edgeId": str(e.get("edgeId")), "sequenceId": e.get("sequenceId", 0),
                                "released": bool(e.get("released", True))} for e in edges]
        self.base_end = (str(base_end["nodeId"]), base_end["sequenceId"])
        self._overrun = False
        self.target = target
        self.order_active = True
        if self.state.selected_fork_target != target:
            self.state.selected_fork_target = target
        held = [n["nodeId"] for n in self.nodes if not n["released"]]
        logger.info("[VDA5050] order %s/%d %s: line %s, nodes %s%s", self.order_id, self.order_update_id,
                    "updated" if update else "accepted", config.cabang_label(target) if target else "(main loop)",
                    " -> ".join([self.last_node_id] + [n["nodeId"] for n in self.nodes]),
                    f" | released up to {self.base_end[0]}, not released: {' '.join(held)}" if held else "")
        self._traffic()
        if not update and self.state.current_mode == "armed" and config.VDA_START_ON_ORDER:
            self.state.kb_start_request = True       # one START press (ARMED only, same checks)
            self.start_deadline = time.monotonic() + 3.0
        self._dirty = True

    def _unsupported(self, a, where):
        aid = str(a.get("actionId", "?"))
        if any(x["actionId"] == aid for x in self.action_states):
            return
        self.action_states.append({"actionId": aid, "actionType": str(a.get("actionType", "?")),
                                   "actionStatus": "FAILED",
                                   "resultDescription": f"not supported by this AGV ({where})"})
        self._error("actionError", f"action {a.get('actionType')} at {where} is not supported",
                    refs={"actionId": aid})

    def _end_order(self, how):
        """how: 'finished' | 'cancelled' | 'aborted'."""
        if not self.order_active:
            return
        if self.nodes:
            last = self.nodes[-1]
            if how == "finished":
                self.last_node_id, self.last_node_seq = last["nodeId"], last["sequenceId"]
        self.nodes, self.edges = [], []
        self.order_active = False
        self.start_deadline = None
        logger.info("[VDA5050] order %s %s", self.order_id, how)
        self._dirty = True

    # ── instant actions ──────────────────────────────────────────────────────
    def on_instant_actions(self, msg):
        acts = msg.get("actions") if "actions" in msg else msg.get("instantActions")
        if not isinstance(acts, list):
            self._error("validationError", "instantActions needs a list 'actions'")
            return
        for a in acts:
            aid = str(a.get("actionId", ""))
            atype = str(a.get("actionType", ""))
            st = {"actionId": aid, "actionType": atype, "actionStatus": "FINISHED", "resultDescription": "",
                  "_instant": True}
            if atype == "startPause":
                self.state.vda_pause = True
                logger.warning("[VDA5050] PAUSE from the fleet manager")
            elif atype == "stopPause":
                self.state.vda_pause = False
                logger.info("[VDA5050] pause ended by the fleet manager")
            elif atype == "cancelOrder":
                if not self.order_active:
                    st["actionStatus"] = "FAILED"
                    st["resultDescription"] = "no order to cancel"
                    self._error("noOrderToCancel", "cancelOrder but no order is running", refs={"actionId": aid})
                elif self.state.current_mode == "running":
                    self.state.vda_cancel_request = True
                    st["actionStatus"] = "RUNNING"     # FINISHED once AUTO has stopped
                    self._cancel_action = st
                    self._end_order("cancelled")
                else:
                    self._end_order("cancelled")
            elif atype == "stateRequest":
                self._dirty = True
            elif atype == "factsheetRequest":
                self._publish("factsheet", self.factsheet(), retain=True)
            else:
                st["actionStatus"] = "FAILED"
                st["resultDescription"] = "not supported by this AGV"
                self._error("actionError", f"instant action {atype} not supported", refs={"actionId": aid})
            self.action_states = [x for x in self.action_states if x["actionId"] != aid] + [st]
            self.action_states = self.action_states[-20:]
        self._dirty = True

    # ── follow what the AGV does ─────────────────────────────────────────────
    def _follow_agv(self):
        s = self.state
        n = getattr(s, "rfid_tag_count", 0)
        if n != self._rfid_seen:
            self._rfid_seen = n
            tag = norm_tag(s.latest_rfid_tag or "")
            # the node the AGV is on read again (start on the homepost tag, the
            # second tag of a double tag) is not a new node
            again = tag == norm_tag(self.last_node_id or "")
            hit = None if again else next((i for i, nd in enumerate(self.nodes)
                                           if norm_tag(nd["nodeId"]) == tag), None)
            if hit is not None:
                passed = self.nodes[hit]
                if not passed["released"] and s.current_mode == "running" and not self._overrun:
                    self._overrun = True
                    self._error("nodeNotReleased", f"drove onto node {passed['nodeId']} that is not released "
                                f"(last released {self.base_end[0]} missed?) - stopped",
                                refs={"nodeId": passed["nodeId"], "orderId": self.order_id})
                self.nodes = self.nodes[hit + 1:]
                self.edges = [e for e in self.edges if e["sequenceId"] > passed["sequenceId"]]
                self.last_node_id, self.last_node_seq = passed["nodeId"], passed["sequenceId"]
            else:
                self.last_node_id = s.latest_rfid_tag or self.last_node_id
            self._dirty = True
        mode = s.current_mode
        if mode != self._last_mode:
            if self._last_mode == "running" and self.order_active:
                end = getattr(s, "last_run_end", None)
                if end == "homepost":
                    self._end_order("finished")
                elif mode in ("emergency",) or s.system_error:
                    self._error("orderError", f"AUTO stopped ({mode}) - order {self.order_id} is on hold; "
                                "START on the AGV continues it, cancelOrder drops it", level="WARNING",
                                refs={"orderId": self.order_id})
                else:
                    self._error("orderError", "AUTO stopped on the AGV (RESET) - order ended",
                                refs={"orderId": self.order_id})
                    self._end_order("aborted")
            if mode == "running":
                self.start_deadline = None
            self._last_mode = mode
            self._dirty = True
        if self._cancel_action is not None and mode != "running":
            self._cancel_action["actionStatus"] = "FINISHED"
            self._cancel_action = None
            self._dirty = True
        if self.start_deadline is not None and time.monotonic() > self.start_deadline:
            self.start_deadline = None
            if s.current_mode != "running":
                self._error("orderError", "AUTO did not start for this order (tape under the sensor? "
                            "START conditions on HOME)", level="WARNING", refs={"orderId": self.order_id})
                self._end_order("aborted")

    # ── traffic control (released / not released nodes) ──────────────────────
    def _traffic(self):
        """The AGV may drive only up to the last released node. Tells
        rfid_processor where to stop (vda_stop_tags) and what is not released
        (vda_horizon_tags), and holds / frees AUTO with state.vda_wait_release.
        Works without the broker too: a lost link keeps the AGV waiting."""
        s = self.state
        nodes = self.nodes if self.order_active else []
        cut = next((i for i, n in enumerate(nodes) if not n["released"]), None)
        if cut is None:
            stop, horizon = set(), set()
        else:
            horizon = {norm_tag(n["nodeId"]) for n in nodes[cut:]}
            stop = {norm_tag(nodes[cut - 1]["nodeId"])} if cut > 0 else set()
        here = norm_tag(self.last_node_id or "")         # read again = not a new node
        s.vda_stop_tags = frozenset(stop - {here})
        s.vda_horizon_tags = frozenset(horizon - stop - {here})
        if not self.order_active:
            self._overrun = False
        hold = self.order_active and s.current_mode == "running" and (cut == 0 or self._overrun)
        if hold:
            nxt = nodes[0]["nodeId"] if nodes else None
            w = s.vda_wait_release or {}
            want = {"node": str(self.last_node_id), "next": nxt, "overrun": bool(self._overrun or w.get("overrun"))}
            if w != want:
                s.vda_wait_release = want
                self._dirty = True
            key = (self.order_id, self.last_node_id, want["overrun"])
            if self._hold_logged != key:
                self._hold_logged = key
                logger.warning("[VDA5050] waiting for release at %s (next node %s not released)%s",
                               self.last_node_id, nxt, " - OVERRUN, wait tag missed" if want["overrun"] else "")
        elif s.vda_wait_release:
            if self.order_active and s.current_mode == "running":
                logger.info("[VDA5050] released up to %s - driving on", self.base_end[0])
            s.vda_wait_release = None
            self._hold_logged = None
            self._dirty = True
        else:
            self._hold_logged = None

    # ── state ────────────────────────────────────────────────────────────────
    def state_body(self):
        s = self.state
        mode = s.current_mode
        lstop = getattr(s, "lidar_stop", None) or {}
        paused = bool(getattr(s, "vda_pause", False))
        wait = getattr(s, "vda_wait_release", None)
        driving = (mode == "running" and not paused and not s.sequence_stop and not wait
                   and lstop.get("reason") not in ("inner", "fault"))
        errors = list(self.errors)
        if s.system_error:
            errors.append({"errorType": "systemError", "errorLevel": "FATAL",
                           "errorDescription": f"hardware link lost: {s.system_error_detail}",
                           "errorReferences": []})
        if s.emergency_active:
            errors.append({"errorType": "emergencyStop", "errorLevel": "FATAL",
                           "errorDescription": "EMERGENCY - release the button and RESET on the AGV",
                           "errorReferences": []})
        if lstop.get("reason") == "fault":
            errors.append({"errorType": "lidarNotReady", "errorLevel": "WARNING",
                           "errorDescription": "lidar not ready - AGV stopped", "errorReferences": []})
        info = [{"infoType": "agvMode", "infoLevel": "INFO", "infoDescription": str(mode).upper()},
                {"infoType": "speedMode", "infoLevel": "INFO", "infoDescription": str(s.speed_mode)},
                {"infoType": "line", "infoLevel": "INFO",
                 "infoDescription": config.cabang_label(s.selected_fork_target)}]
        if s.sequence_stop:
            info.append({"infoType": "stationStop", "infoLevel": "INFO", "infoDescription": "stopped at a station"})
        if self.order_active and mode == "armed":
            info.append({"infoType": "waitingForStart", "infoLevel": "INFO",
                         "infoDescription": "line selected - waiting for START on the AGV"})
        if wait:
            info.append({"infoType": "waitingForRelease", "infoLevel": "INFO",
                         "infoDescription": f"stopped at {wait.get('node')} - next node {wait.get('next')} "
                                            "not released"})
        return {
            "orderId": self.order_id, "orderUpdateId": self.order_update_id, "zoneSetId": "",
            "lastNodeId": str(self.last_node_id or ""), "lastNodeSequenceId": int(self.last_node_seq),
            "nodeStates": [dict(n) for n in self.nodes], "edgeStates": [dict(e) for e in self.edges],
            "driving": bool(driving), "paused": paused, "newBaseRequest": bool(wait),
            "distanceSinceLastNode": 0.0,
            "actionStates": [{k: v for k, v in a.items() if not k.startswith("_")} for a in self.action_states],
            "batteryState": {"batteryCharge": float(config.VDA_BATTERY_CHARGE), "charging": False},
            "operatingMode": ("MANUAL" if mode == "manual" else
                              "SERVICE" if mode in ("autotune", "calibrate", "rotate") else "AUTOMATIC"),
            "errors": errors, "informations": info, "loads": [],
            "safetyState": {"eStop": "MANUAL" if s.emergency_active else "NONE",
                            "fieldViolation": lstop.get("reason") == "inner"},
        }

    def _maybe_publish_state(self):
        if not self.connected:
            return
        body = self.state_body()
        sig = json.dumps(body, sort_keys=True)
        now = time.monotonic()
        changed = sig != self._state_sig
        if (changed and now - self._last_state_t >= 0.2) or self._dirty and now - self._last_state_t >= 0.2 \
                or now - self._last_state_t >= config.VDA_STATE_PERIOD_S:
            self._publish("state", body)
            self._state_sig, self._last_state_t, self._dirty = sig, now, False

    def _status_for_hmi(self):
        self.state.vda_status = {
            "enabled": True, "connected": self.connected, "broker": f"{config.VDA_BROKER_HOST}:{config.VDA_BROKER_PORT}",
            "agv": self.base, "order_id": self.order_id if self.order_active else None,
            "line": config.cabang_label(self.target) if self.order_active else None,
            "nodes_left": len(self.nodes), "paused": bool(getattr(self.state, "vda_pause", False)),
            "waiting_start": self.order_active and self.state.current_mode == "armed",
            "wait_release": getattr(self.state, "vda_wait_release", None),
            "released_to": self.base_end[0] if self.order_active and any(not n["released"] for n in self.nodes)
            else None,
            "last_error": self.errors[-1]["errorDescription"] if self.errors else None,
        }

    # ── factsheet ────────────────────────────────────────────────────────────
    def factsheet(self):
        fs = config.VDA_FACTSHEET
        return {
            "typeSpecification": {
                "seriesName": fs.get("seriesName", "AGV KIM2A"),
                "seriesDescription": fs.get("seriesDescription", "Magnetic tape AGV, RFID route tags"),
                "agvKinematic": "DIFF", "agvClass": fs.get("agvClass", "CARRIER"),
                "maxLoadMass": float(fs.get("maxLoadMass", 0)),
                "localizationTypes": ["RFID"], "navigationTypes": ["PHYSICAL_LINE_GUIDED"]},
            "physicalParameters": {
                "speedMin": 0.0, "speedMax": float(config.AUTO_TARGET_MAX_SPEED),
                "accelerationMax": float(fs.get("accelerationMax", 0.5)),
                "decelerationMax": float(fs.get("decelerationMax", 0.5)),
                "heightMin": float(fs.get("heightMin", 0.0)), "heightMax": float(fs.get("heightMax", 0.0)),
                "width": float(fs.get("width", 0.0)), "length": float(fs.get("length", 0.0))},
            "protocolLimits": {"maxStringLens": {}, "maxArrayLens": {},
                               "timing": {"minOrderInterval": 1.0, "minStateInterval": 0.2,
                                          "defaultStateInterval": float(config.VDA_STATE_PERIOD_S)}},
            "protocolFeatures": {
                "optionalParameters": [],
                "agvActions": [{"actionType": t, "actionScopes": ["INSTANT"], "actionDescription": d}
                               for t, d in (("startPause", "hold AUTO on the spot"),
                                            ("stopPause", "drive on"),
                                            ("cancelOrder", "end AUTO, back to ARMED"),
                                            ("stateRequest", "send the state now"),
                                            ("factsheetRequest", "send the factsheet now"))]},
            "agvGeometry": {}, "loadSpecification": {},
        }


async def vda5050_task(state):
    """main.py task: returns at once when vda5050.ENABLED is false."""
    if not config.VDA_ENABLED:
        return
    try:
        import paho.mqtt.client  # noqa: F401
    except ImportError:
        logger.error("[VDA5050] paho-mqtt is not installed: pip install paho-mqtt  (VDA 5050 off)")
        return
    await Vda5050Agv(state).run()
