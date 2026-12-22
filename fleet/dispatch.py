"""Call queue and job dispatch for the Goodyear fleet. Pure: no MQTT, no clock (the caller passes `now`).

Owner 2026-12-21: first called, first served. A line calls once (a second call while one is open is a
duplicate); the oldest open call goes to the AGV at the FRONT of the HOME queue - the three HOME slots
are in series, so only the front AGV can leave. If the front AGV cannot take a job (offline, faulted,
manual) nobody leaves until it can or the operator moves it to the back (set_home_order).

    call(line, now)                  -> (ok, text)
    tick(states, now)                -> [(agv, line, order_id)] jobs to send as orders now
    order(manufacturer, serial, line, order_id, header_id, timestamp) -> the VDA 5050 order body

A job is finished when the AGV's state shows the order with no node left, standing at HOME: the AGV joins
the back of the HOME queue. An order the AGV never takes up, or drops before its dock, puts the call back
at the front of the queue.
"""

from __future__ import annotations

from fleet import goodyear as gy

FRESH_S = 5.0  # an AGV not heard for this long is not given a job
SETTLE_S = 5.0  # after the previous AGV drove off: time for the next one to move up to the front
TAKE_UP_S = 15.0  # an order not seen in the AGV's state by then is dropped and the call re-queued


class Dispatcher:
    def __init__(self, lines, home_order, make_order_id):
        self.lines = list(lines)
        self.home_queue = list(home_order)  # front first
        self.calls = []  # [{"line","t"}], oldest first
        self.jobs = {}  # agv -> {"line","order_id","call_t","sent","seen","docked"}
        self.make_order_id = make_order_id
        self.events = []
        self.done = []  # (line, call_t, finished_t) for statistics
        self.leaving = None  # (agv, departed_t or None): the last one sent off HOME

    # ------------------------------------------------------------------ inputs
    def call(self, line, now):
        if line not in self.lines:
            return False, f"unknown line {line}"
        if any(c["line"] == line for c in self.calls) or any(j["line"] == line for j in self.jobs.values()):
            return False, f"{line} already called"
        self.calls.append({"line": line, "t": now})
        self.events.append(("info", f"call {line}"))
        return True, f"{line} queued ({len(self.calls)} waiting)"

    def cancel_call(self, line):
        before = len(self.calls)
        self.calls = [c for c in self.calls if c["line"] != line]
        return before != len(self.calls)

    def set_home_order(self, order):
        """Operator: the AGVs standing at HOME, front first (for example to send a broken one to the back)."""
        idle = [a for a in self.home_queue]
        if sorted(order) != sorted(idle):
            return False, f"the HOME queue holds {idle}"
        self.home_queue = list(order)
        return True, f"HOME queue now {order}"

    # ------------------------------------------------------------------ the tick
    def tick(self, states, now):
        """states: {agv: (state_dict, station_time_of_state)}."""
        self._follow_jobs(states, now)
        out = []
        if self.leaving is not None:
            agv, departed = self.leaving
            st, _t = states.get(agv, (None, None))
            if (
                departed is None
                and st is not None
                and st.get("driving")
                and agv in self.jobs
                and st.get("orderId") == self.jobs[agv]["order_id"]
            ):
                self.leaving = (agv, now)
            elif departed is not None and now - departed >= SETTLE_S:
                self.leaving = None
            elif agv not in self.jobs:
                self.leaving = None  # the job ended before it left (refused, dropped)
        while self.calls and self.home_queue and self.leaving is None:
            front = self.home_queue[0]
            if not self._can_take(front, states, now):
                break
            call = self.calls.pop(0)
            oid = self.make_order_id(call["line"])
            self.jobs[front] = {
                "line": call["line"],
                "order_id": oid,
                "call_t": call["t"],
                "sent": now,
                "seen": False,
                "docked": False,
            }
            self.home_queue.pop(0)
            self.events.append(("info", f"{call['line']} -> {front} ({oid}), waited {now - call['t']:.0f} s"))
            out.append((front, call["line"], oid))
            self.leaving = (front, None)  # the next one waits until this one has driven off
        return out

    def _can_take(self, agv, states, now):
        st, t = states.get(agv, (None, None))
        if st is None or now - t > FRESH_S:
            return False
        if self.leaving is None and t < now - FRESH_S:
            return False
        if st.get("operatingMode", "AUTOMATIC") != "AUTOMATIC":
            return False
        if any(e.get("errorLevel") == "FATAL" for e in st.get("errors") or []):
            return False
        if any(e.get("errorType") == "NOT_READY" for e in st.get("errors") or []):
            return False  # settling after it arrived, trolley not confirmed, not at HOME: it would refuse
        return not st.get("nodeStates") and not st.get("driving")

    def _follow_jobs(self, states, now):
        for agv, job in list(self.jobs.items()):
            st, _t = states.get(agv, (None, None))
            if st is None:
                continue
            mine = st.get("orderId") == job["order_id"]
            if mine:
                job["seen"] = True
                if st.get("lastNodeId") == gy.dock_node(job["line"]):
                    job["docked"] = True
            refused = any(
                any(
                    r.get("referenceKey") == "orderId" and r.get("referenceValue") == job["order_id"]
                    for r in e.get("errorReferences") or []
                )
                for e in st.get("errors") or []
            )
            if (
                mine
                and not refused  # cancelled at HOME before it left: also "at HOME, no node left"
                and not st.get("nodeStates")
                and st.get("lastNodeId") == gy.HOME_NODE
                and job["seen"]
                and not st.get("driving")
            ):
                del self.jobs[agv]
                self.home_queue.append(agv)
                self.done.append((job["line"], job["call_t"], now))
                self.events.append(("info", f"{agv} back at HOME from {job['line']}"))
            elif refused or (job["seen"] and not mine) or (not job["seen"] and now - job["sent"] > TAKE_UP_S):
                del self.jobs[agv]
                why = "refused" if refused else "dropped" if job["seen"] else "never taken up"
                if not job["docked"]:
                    self.calls.insert(0, {"line": job["line"], "t": job["call_t"]})
                self.events.append(
                    (
                        "warn",
                        f"{agv}: order {job['order_id']} {why}"
                        + ("" if job["docked"] else f"; call {job['line']} back at the front")
                        + f". {agv} is out of the HOME queue until an operator puts it back",
                    )
                )

    def status(self, now):
        return {
            "calls": [{"line": c["line"], "waiting_s": round(now - c["t"], 1)} for c in self.calls],
            "home_queue": list(self.home_queue),
            "jobs": {a: {k: j[k] for k in ("line", "order_id", "docked")} for a, j in self.jobs.items()},
        }


def order(manufacturer, serial, line, order_id, header_id, timestamp, seen_state=0):
    """A Goodyear job as a VDA 5050 3.0 order: HOME (hook the empty lorry) -> the line's dock (swap) ->
    PAINT (drop the full lorry) -> HOME (join the queue). The AGV compares it node by node with its own
    copy (amr_station.vda_order, lorry jobs). seen_state: the headerId of the AGV's newest state; an order
    naming one older than 5 s is refused as stale."""

    def node(nid, seq, action):
        acts = (
            [
                {
                    "actionId": f"{order_id}:{action}:{nid}",
                    "actionType": action,
                    "blockingType": "HARD",
                    "actionParameters": [{"key": "line", "value": line}],
                }
            ]
            if action
            else []
        )
        return {"nodeId": nid, "sequenceId": seq, "released": True, "actions": acts}

    names = [
        (gy.HOME_NODE, "hookLorry"),
        (gy.dock_node(line), "swapLorry"),
        (gy.PAINT_NODE, "dropLorry"),
        (gy.HOME_NODE, None),
    ]
    nodes = [node(n, 2 * k, a) for k, (n, a) in enumerate(names)]
    edges = [
        {
            "edgeId": f"{nodes[k]['nodeId']}-{nodes[k + 1]['nodeId']}",
            "sequenceId": 2 * k + 1,
            "released": True,
            "startNodeId": nodes[k]["nodeId"],
            "endNodeId": nodes[k + 1]["nodeId"],
            "actions": [],
        }
        for k in range(len(nodes) - 1)
    ]
    return {
        "headerId": header_id,
        "timestamp": timestamp,
        "version": "3.0.0",
        "manufacturer": manufacturer,
        "serialNumber": serial,
        "orderId": order_id,
        "orderUpdateId": 0,
        "seenStateHeaderId": seen_state,
        "nodes": nodes,
        "edges": edges,
    }
