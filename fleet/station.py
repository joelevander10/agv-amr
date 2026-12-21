"""The Goodyear main station: traffic (RELEASE zones, main line first) and job dispatch (first called,
first served) for the three AGVs over VDA 5050 3.0 / MQTT, with a small web page for the operator.

    pip install paho-mqtt
    python3 -m fleet.station --config fleet/station.example.json
    # web page: http://<station>:8090/

One thread runs the logic (Station.step); paho's network thread and the web server only queue things for
it. Every decision is in fleet/zone_authority.py and fleet/dispatch.py (pure, tested); this file is the
plumbing: topics, envelopes, persistence, the page.

Topics (the AGV side is amr_station/mqtt_link.py):  vda5050/v3/<manufacturer>/<serial>/<name>
    in:  state, connection          out: responses (zone grants), order (jobs; only with send_orders)
"""

from __future__ import annotations

import argparse
import collections
import datetime
import html
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from fleet import dispatch as dsp
from fleet import goodyear as gy
from fleet.zone_authority import ZoneAuthority

STATE_FILE = "station.json"


def utc_now() -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def utc_stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")


class Station:
    """The logic thread's state. `link` needs publish(topic, payload_dict) and nothing else."""

    def __init__(self, cfg, link, now, wall=utc_now, stamp=utc_stamp):
        self.cfg = cfg
        self.link = link
        self.wall, self.stamp = wall, stamp
        self.man = cfg.get("manufacturer", "gvi")
        self.agvs = list(cfg["agvs"])
        self.send_orders = bool(cfg.get("send_orders", False))
        self.state_dir = os.path.expanduser(cfg.get("state_dir", "~/.goodyear-station"))
        os.makedirs(self.state_dir, exist_ok=True)
        self.states = {}  # serial -> (state, station time)
        self.conn = {}  # serial -> (connectionState, station time)
        self.header = collections.defaultdict(int)  # per (serial, topic)
        self.log = collections.deque(maxlen=200)
        doc = self._load()
        stamp_fn = self.stamp
        self.disp = dsp.Dispatcher(
            gy.LINES, doc.get("home_queue") or self.agvs, lambda line: gy.order_id(line, stamp_fn())
        )
        for c in doc.get("calls") or []:
            if c.get("line") in gy.LINES:
                self.disp.calls.append({"line": c["line"], "t": now - float(c.get("waited_s", 0))})
        for agv, j in (doc.get("jobs") or {}).items():
            if agv in self.agvs and j.get("line") in gy.LINES:
                # Restored jobs count as taken up: the AGV's state decides from here (done, dropped).
                self.disp.jobs[agv] = {
                    "line": j["line"],
                    "order_id": j["order_id"],
                    "sent": now,
                    "call_t": now - float(j.get("age_s", 0)),
                    "seen": True,
                    "docked": bool(j.get("docked")),
                }
        za = doc.get("zones")
        if za and za.get("zone_set_id") == gy.ZONE_SET_ID:
            self.za = ZoneAuthority.from_dict(za, gy.vda_zones(), self.agvs, self._approach, now)
        else:
            self.za = ZoneAuthority(gy.ZONE_SET_ID, gy.vda_zones(), self.agvs, self._approach, now)
        self._saved = None
        self.note(
            "info",
            f"station up: AGVs {self.agvs}, zone set {gy.ZONE_SET_ID}, "
            f"orders {'SENT' if self.send_orders else 'NOT sent (send_orders false)'}",
        )

    # ------------------------------------------------------------------ inputs (logic thread only)
    def on_message(self, topic, payload, now):
        parts = topic.split("/")
        if len(parts) != 5 or parts[0] != "vda5050" or parts[2] != self.man:
            return
        serial, name = parts[3], parts[4]
        if serial not in self.agvs:
            return
        try:
            doc = json.loads(payload)
        except ValueError:
            self.note("warn", f"{serial}/{name}: not JSON")
            return
        if name == "state" and isinstance(doc, dict):
            self.states[serial] = (doc, now)
            self._respond(self.za.on_state(serial, doc, now))
        elif name == "connection" and isinstance(doc, dict):
            cs = doc.get("connectionState", "")
            prev = self.conn.get(serial, ("", 0))[0]
            self.conn[serial] = (cs, now)
            if cs != prev:
                self.note("info" if cs == "ONLINE" else "warn", f"{serial} {cs}")

    def station_reconnected(self):
        self.za.station_reconnected()
        self.note("warn", "station MQTT reconnected: zone holders need a fresh confirmation")

    def command(self, cmd, args, now):
        """From the web page. Returns (ok, text)."""
        if cmd == "call":
            ok, text = self.disp.call(args.get("line", ""), now)
        elif cmd == "cancel_call":
            ok = self.disp.cancel_call(args.get("line", ""))
            text = f"call {args.get('line')} cancelled" if ok else "no such call"
        elif cmd in ("clear", "revoke"):
            if args.get("checked") != "yes":
                return False, "tick 'checked on the floor' first"
            fn = self.za.operator_clear if cmd == "clear" else self.za.operator_revoke
            ok, text = fn(args.get("zone", ""), now)
        elif cmd == "resolve":
            if args.get("checked") != "yes":
                return False, "tick 'checked on the floor' first"
            ok, text = self.za.operator_resolve(now)
        elif cmd == "home_order":
            order = [a.strip() for a in args.get("order", "").split(",") if a.strip()]
            missing = [a for a in order if a not in self.agvs]
            if missing:
                return False, f"unknown AGV {missing}"
            if any(a in self.disp.jobs for a in order):
                return False, "an AGV on a job cannot be put in the HOME queue"
            self.disp.home_queue = order
            ok, text = True, f"HOME queue now {order} (front first)"
        else:
            return False, f"unknown command {cmd}"
        self.note("info" if ok else "warn", f"operator: {cmd} {args}: {text}")
        return ok, text

    # ------------------------------------------------------------------ the tick
    def step(self, now):
        self._respond(self.za.tick(now))
        for agv, line, oid in self.disp.tick(self.states, now):
            body = dsp.order(self.man, agv, line, oid, self._next(agv, "order"), self.wall())
            if self.send_orders:
                self.link.publish(self._topic(agv, "order"), body)
            self.note("info", f"job {line} -> {agv} ({oid})" + ("" if self.send_orders else " [not sent]"))
        for src in (self.za.events, self.disp.events):
            while src:
                self.note(*src.pop(0))
        self._persist(now)

    # ------------------------------------------------------------------ status
    def status(self, now):
        agvs = {}
        for a in self.agvs:
            st, t = self.states.get(a, ({}, None))
            agvs[a] = {
                "heard_s": None if t is None else round(now - t, 1),
                "connection": self.conn.get(a, ("?", 0))[0],
                "order": st.get("orderId", ""),
                "last_node": st.get("lastNodeId", ""),
                "driving": st.get("driving"),
                "mode": st.get("operatingMode", ""),
                "errors": [e.get("errorType", "") for e in st.get("errors") or []],
            }
        return {
            "agvs": agvs,
            "dispatch": self.disp.status(now),
            "zones": self.za.status(now),
            "send_orders": self.send_orders,
            "log": list(self.log)[-40:],
        }

    # ------------------------------------------------------------------ internals
    def _approach(self, agv, zone, state):
        line = gy.line_of_order(state.get("orderId", ""))
        if line is None:
            return "main"
        return gy.approach(line, gy.last_stop(line, state.get("lastNodeId", "")), zone)

    def _topic(self, agv, name):
        return f"vda5050/v3/{self.man}/{agv}/{name}"

    def _next(self, agv, name):
        n = self.header[(agv, name)]
        self.header[(agv, name)] = n + 1
        return n

    def _respond(self, out):
        by = collections.defaultdict(list)
        for agv, rid, grant in out:
            by[agv].append({"requestId": rid, "grantType": grant})
        for agv, rows in by.items():
            self.link.publish(
                self._topic(agv, "responses"),
                {
                    "headerId": self._next(agv, "responses"),
                    "timestamp": self.wall(),
                    "version": "3.0.0",
                    "manufacturer": self.man,
                    "serialNumber": agv,
                    "responses": rows,
                },
            )

    def note(self, level, text):
        line = f"{datetime.datetime.now().strftime('%H:%M:%S')} {level.upper():8s} {text}"
        self.log.append(line)
        print(line, flush=True)

    def _load(self):
        try:
            with open(os.path.join(self.state_dir, STATE_FILE)) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _persist(self, now):
        doc = {
            "zones": self.za.to_dict(),
            "home_queue": self.disp.home_queue,
            "calls": [{"line": c["line"], "waited_s": now - c["t"]} for c in self.disp.calls],
            "jobs": {
                a: {
                    "line": j["line"],
                    "order_id": j["order_id"],
                    "docked": j["docked"],
                    "age_s": now - j["call_t"],
                }
                for a, j in self.disp.jobs.items()
            },
        }
        key = json.dumps(
            {
                **doc,
                "calls": [c["line"] for c in doc["calls"]],
                "jobs": {a: [j["order_id"], j["docked"]] for a, j in doc["jobs"].items()},
            },
            sort_keys=True,
        )
        if key == self._saved:
            return
        path = os.path.join(self.state_dir, STATE_FILE)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(doc, fh, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        self._saved = key


# ---------------------------------------------------------------------------------- MQTT
class PahoLink:
    def __init__(self, cfg, inbox):
        import paho.mqtt.client as mqtt  # noqa: PLC0415 - only on the station

        self.inbox = inbox
        self.connects = 0
        self.c = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=cfg.get("client_id", "goodyear-station"),
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        if cfg.get("username"):
            self.c.username_pw_set(cfg["username"], cfg.get("password", ""))
        man = cfg.get("manufacturer", "gvi")
        self.subs = [(f"vda5050/v3/{man}/+/state", 0), (f"vda5050/v3/{man}/+/connection", 1)]
        self.c.on_connect = self._on_connect
        self.c.on_message = lambda _c, _u, msg: self.inbox.append(("msg", msg.topic, bytes(msg.payload)))
        self.c.reconnect_delay_set(1, 10)
        self.c.connect_async(
            cfg.get("broker_host", "127.0.0.1"), int(cfg.get("broker_port", 1883)), keepalive=15
        )
        self.c.loop_start()

    def _on_connect(self, _c, _u, _flags, reason_code, _props=None):
        if getattr(reason_code, "is_failure", False):
            return
        self.connects += 1
        self.c.subscribe(self.subs)
        if self.connects > 1:
            self.inbox.append(("reconnected",))

    def publish(self, topic, body):
        self.c.publish(topic, json.dumps(body), qos=0)

    def stop(self):
        self.c.loop_stop()
        self.c.disconnect()


# ---------------------------------------------------------------------------------- web page
PAGE = """<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=2>
<title>Goodyear station</title><style>
body{{font:14px system-ui,sans-serif;margin:16px;color:#1b2430}} h1{{font-size:18px}}
h2{{font-size:15px;margin:18px 0 6px}}
table{{border-collapse:collapse}} td,th{{border:1px solid #cfd6df;padding:3px 8px;text-align:left}}
th{{background:#1b3a5c;color:#fff}} .bad{{color:#a1271b;font-weight:600}} .ok{{color:#2f6f3a}}
form{{display:inline;margin:0}} button{{margin:1px}} pre{{background:#f3f4f6;padding:8px;font-size:12px}}
</style><h1>Goodyear main station</h1>{critical}
<p>Orders are <b>{orders}</b>. Priority: main line first, then first called.</p>
<h2>AGVs</h2><table><tr><th>AGV<th>heard<th>link<th>order<th>last node<th>driving<th>mode<th>errors</tr>
{agvs}</table>
<p>HOME queue (front first): <b>{home}</b>
<form method=post action=/cmd><input type=hidden name=cmd value=home_order>
<input name=order size=20 value="{home}">
<button>set</button></form></p>
<h2>Calls</h2><p>{calls}</p><p>{call_buttons}</p>
<h2>Jobs</h2><table><tr><th>AGV<th>line<th>order<th>docked</tr>{jobs}</table>
<h2>Zones</h2><table><tr><th>zone<th>kind<th>holder<th>held<th>state<th>operator</tr>{zones}</table>
<h2>Waiting</h2><table><tr><th>AGV<th>zone<th>from<th>waited</tr>{waiting}</table>
<h2>Log</h2><pre>{log}</pre>"""


def render(s):
    e = html.escape
    agvs = "".join(
        f"<tr><td>{e(a)}<td>{'' if v['heard_s'] is None else str(v['heard_s']) + ' s'}"
        f"<td>{e(v['connection'])}<td>{e(v['order'])}<td>{e(v['last_node'])}<td>{v['driving']}"
        f"<td>{e(v['mode'])}<td class=bad>{e(', '.join(v['errors']))}</tr>"
        for a, v in s["agvs"].items()
    )
    d = s["dispatch"]
    calls = ", ".join(f"{e(c['line'])} ({c['waiting_s']:.0f} s)" for c in d["calls"]) or "none"
    btn = "".join(
        f"<form method=post action=/cmd><input type=hidden name=cmd value=call>"
        f"<input type=hidden name=line value='{e(line)}'><button>call {e(line)}</button></form>"
        for line in gy.LINES
    )
    jobs = "".join(
        f"<tr><td>{e(a)}<td>{e(j['line'])}<td>{e(j['order_id'])}<td>{j['docked']}</tr>"
        for a, j in d["jobs"].items()
    )
    kinds = gy.vda_zones()
    rows = []
    for z, h in s["zones"]["zones"].items():
        ops = ""
        if h:
            for cmd in ("clear", "revoke"):
                ops += (
                    f"<form method=post action=/cmd><input type=hidden name=cmd value={cmd}>"
                    f"<input type=hidden name=zone value='{e(z)}'><label><input type=checkbox name=checked "
                    f"value=yes>checked on the floor</label><button>{cmd}</button></form> "
                )
        state = (
            ""
            if not h
            else (
                "<span class=bad>release unconfirmed</span>"
                if h["unconfirmed"]
                else "<span class=bad>revoked</span>"
                if h["revoked"]
                else "<span class=ok>held</span>"
            )
        )
        rows.append(
            f"<tr><td>{e(z)}<td>{e(kinds.get(z, ''))}<td>{e(h['holder']) if h else ''}"
            f"<td>{'' if not h else str(h['held_s']) + ' s'}<td>{state}<td>{ops}</tr>"
        )
    waiting = "".join(
        f"<tr><td>{e(w['agv'])}<td>{e(w['zone'])}<td>{e(w['approach'])} line<td>{w['waited_s']} s</tr>"
        for w in s["zones"]["waiting"]
    )
    crit = s["zones"]["critical"]
    critical = ""
    if crit:
        critical = (
            f"<p class=bad>CRITICAL: {e(crit)}. Nothing is granted until the floor is checked.</p>"
            "<form method=post action=/cmd><input type=hidden name=cmd value=resolve><label><input "
            "type=checkbox name=checked value=yes>checked on the floor</label><button>resolve</button></form>"
        )
    if s["zones"]["deadlock"]:
        critical += f"<p class=bad>Wait-for cycle: {e(' -> '.join(s['zones']['deadlock']))}</p>"
    return PAGE.format(
        critical=critical,
        orders="SENT" if s["send_orders"] else "NOT sent (send_orders false)",
        agvs=agvs,
        home=e(", ".join(d["home_queue"])),
        calls=calls,
        call_buttons=btn,
        jobs=jobs,
        zones="".join(rows),
        waiting=waiting,
        log=e("\n".join(reversed(s["log"]))),
    )


def serve(port, inbox, snapshot):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, code, body, ctype):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/status.json":
                self._send(200, json.dumps(snapshot["status"], indent=1), "application/json")
            elif self.path in ("/", "/index.html"):
                self._send(200, render(snapshot["status"]), "text/html; charset=utf-8")
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
            cmd = form.pop("cmd", "")
            done = threading.Event()
            box = {}
            inbox.append(("cmd", cmd, form, box, done))
            done.wait(3.0)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    with open(args.config) as fh:
        cfg = json.load(fh)
    inbox = collections.deque()
    link = PahoLink(cfg, inbox)
    st = Station(cfg, link, time.monotonic())
    snapshot = {"status": st.status(time.monotonic())}
    serve(int(cfg.get("http_port", 8090)), inbox, snapshot)
    st.note("info", f"web page on port {cfg.get('http_port', 8090)}")
    try:
        while True:
            now = time.monotonic()
            while inbox:
                item = inbox.popleft()
                if item[0] == "msg":
                    st.on_message(item[1], item[2], now)
                elif item[0] == "reconnected":
                    st.station_reconnected()
                elif item[0] == "cmd":
                    _, cmd, form, box, done = item
                    box["result"] = st.command(cmd, form, now)
                    done.set()
            st.step(now)
            snapshot["status"] = st.status(now)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        link.stop()


if __name__ == "__main__":
    main()
