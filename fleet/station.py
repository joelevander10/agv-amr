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
from fleet import layout as lay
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
        self.stopped = {}  # serial -> (lastNodeId, station time it stopped) while it has an order
        self.late_calls = 0  # a line called again before its last call was served
        self.time_scale = float(cfg.get("time_scale", 1.0))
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
            if doc.get("driving") or not doc.get("nodeStates"):  # stopped on a job only
                self.stopped.pop(serial, None)
            else:
                node = doc.get("lastNodeId", "")
                if self.stopped.get(serial, (None,))[0] != node:
                    self.stopped[serial] = (node, now)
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
            if not ok and text.endswith("already called"):
                self.late_calls += 1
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
        self._now = now
        self._respond(self.za.tick(now))
        for agv, line, oid in self.disp.tick(self.states, now):
            seen = (self.states.get(agv) or ({}, now))[0].get("headerId", 0)
            body = dsp.order(self.man, agv, line, oid, self._next(agv, "order"), self.wall(), seen)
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
        lane_docks = {gy.dock_node(line) for line in lay.lane_docks()}
        for a in self.agvs:
            st, t = self.states.get(a, ({}, None))
            pos = st.get("agvPosition") or {}
            stop = self.stopped.get(a)
            agvs[a] = {
                "heard_s": None if t is None else round(now - t, 1),
                "connection": self.conn.get(a, ("?", 0))[0],
                "order": st.get("orderId", ""),
                "last_node": st.get("lastNodeId", ""),
                "driving": st.get("driving"),
                "mode": st.get("operatingMode", ""),
                "errors": [e.get("errorType", "") for e in st.get("errors") or []],
                "info": [
                    i.get("infoDescription") or i.get("infoType", "") for i in st.get("information") or []
                ],
                "stopped_s": None if stop is None else round(now - stop[1], 1),
                "on_lane": bool(stop) and stop[0] in lane_docks,
                "loaded": bool(st.get("loads")),
                "pos": [pos.get("x"), pos.get("y"), pos.get("theta")]
                if pos.get("mapId") == lay.LAYOUT_MAP_ID and pos.get("positionInitialized", True)
                else None,
            }
        done = self.disp.done[-30:]
        return {
            "agvs": agvs,
            "dispatch": self.disp.status(now),
            "zones": self.za.status(now),
            "send_orders": self.send_orders,
            "stats": {
                "jobs_done": len(self.disp.done),
                "late_calls": self.late_calls,
                "call_to_home_min": round(sum(f - c for _l, c, f in done) / len(done) / 60, 1)
                if done
                else None,
                "clock_s": round(now, 1),
                "time_scale": self.time_scale,
            },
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
        # In the live simulation (time_scale != 1) the log shows the simulated clock, not the wall clock.
        stamp = (
            datetime.datetime.now().strftime("%H:%M:%S")
            if self.time_scale == 1
            else "sim " + _clock(getattr(self, "_now", 0.0))
        )
        line = f"{stamp} {level.upper():8s} {text}"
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
PANEL = """{critical}
<p>Orders are <b>{orders}</b>. Priority: main line first, then first called. {stats}</p>
<h2>AGVs</h2><table><tr><th>AGV<th>heard<th>link<th>order<th>last node<th>driving<th>stopped<th>mode
<th>errors</tr>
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

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Goodyear station</title><style>
body{{font:14px system-ui,sans-serif;margin:16px;color:#1b2430}} h1{{font-size:18px;margin:0 0 8px}}
h2{{font-size:15px;margin:18px 0 6px}}
table{{border-collapse:collapse}} td,th{{border:1px solid #cfd6df;padding:3px 8px;text-align:left}}
th{{background:#1b3a5c;color:#fff}} .bad{{color:#a1271b;font-weight:600}} .ok{{color:#2f6f3a}}
.warn{{color:#a15c00;font-weight:600}}
form{{display:inline;margin:0}} button{{margin:1px}} pre{{background:#f3f4f6;padding:8px;font-size:12px}}
#wrap{{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start}} #mapbox{{flex:1 1 560px;max-width:760px}}
#map{{width:100%;background:#f7f8fa;border:1px solid #cfd6df;border-radius:6px}}
#panel{{flex:1 1 520px}} .key span{{display:inline-block;margin-right:10px;font-size:12px}}
.key i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}}
</style><h1>Goodyear main station</h1>
<div id=wrap><div id=mapbox><canvas id=map width=760 height=700></canvas>
<p class=key><span><i style="background:#2b6cb0"></i>agv1</span>
<span><i style="background:#c05621"></i>agv2</span>
<span><i style="background:#2f855a"></i>agv3</span><span><i style="background:#e8b4b4"></i>zone held</span>
<span><i style="background:#f6d58e"></i>zone asked</span>
<span><i style="background:#cfd6df"></i>zone free</span>
<span>&#9632; red label: dock on the lane</span></p></div>
<div id=panel>{panel}</div></div>
<script>
const C = ["#2b6cb0", "#c05621", "#2f855a", "#6b46c1"];
let L = null, S = null;
const cv = document.getElementById("map"), g = cv.getContext("2d");
let k = 1, ox = 0, oy = 0;
function fit() {{
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of Object.values(L.edges).flat()) {{ x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]);
    x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]); }}
  k = Math.min((cv.width - 40) / (x1 - x0), (cv.height - 40) / (y1 - y0));
  ox = 20 - x0 * k + (cv.width - 40 - (x1 - x0) * k) / 2; oy = 20 - y0 * k;
}}
const X = p => p[0] * k + ox, Y = p => p[1] * k + oy;
function line(pts, w, c) {{ g.beginPath();
  pts.forEach((p, i) => i ? g.lineTo(X(p), Y(p)) : g.moveTo(X(p), Y(p)));
  g.lineWidth = w; g.strokeStyle = c; g.lineCap = "round"; g.lineJoin = "round"; g.stroke(); }}
function draw() {{
  if (!L) return;
  g.clearRect(0, 0, cv.width, cv.height);
  for (const pts of Object.values(L.edges)) line(pts, 9, "#dfe3e8");
  const held = S ? S.zones.zones : {{}}, asked = new Set(S ? S.zones.waiting.map(w => w.zone) : []);
  const names = S ? Object.keys(S.agvs) : [];
  for (const z of L.zones) {{
    const h = held[z.id];
    line(z.pts, 9, h ? "#e8b4b4" : asked.has(z.id) ? "#f6d58e" : "#cfd6df");
  }}
  for (const pts of Object.values(L.edges)) line(pts, 1.5, "#8a96a3");
  g.font = "11px system-ui"; g.textBaseline = "middle";
  for (const m of L.marks) {{
    g.fillStyle = m.on_lane ? "#a1271b" : "#1b2430";
    g.fillRect(X(m.xy) - 2.5, Y(m.xy) - 2.5, 5, 5);
    g.fillText(m.label, X(m.xy) + 6, Y(m.xy) - 7);
  }}
  for (const z of L.zones) {{
    const h = held[z.id];
    if (h) {{ const p = z.pts[Math.floor(z.pts.length / 2)];
      g.fillStyle = C[names.indexOf(h.holder)] || "#000";
      g.font = "bold 10px system-ui"; g.fillText(z.id, X(p) + 6, Y(p) + 8); g.font = "11px system-ui"; }}
  }}
  if (!S) return;
  names.forEach((n, i) => {{
    const a = S.agvs[n]; if (!a.pos || a.pos[0] == null) return;
    const px = [a.pos[0] / L.mpp, -a.pos[1] / L.mpp], th = a.pos[2] || 0;
    const cx = X(px), cy = Y(px), m = k / L.mpp;
    g.save(); g.translate(cx, cy); g.rotate(-th);
    if (a.loaded) {{ g.fillStyle = "#9aa5b1";
      g.fillRect(-L.train_m * m, -0.45 * m, (L.train_m - L.bare_m - 0.25) * m, 0.9 * m); }}
    g.fillStyle = C[i]; g.fillRect(-L.bare_m * m, -0.5 * m, L.bare_m * m, 1.0 * m);
    g.restore();
    g.beginPath(); g.arc(cx, cy, 3, 0, 7); g.fillStyle = "#fff"; g.fill();
    g.fillStyle = C[i]; g.font = "bold 12px system-ui";
    let tag = n; if (a.stopped_s != null) tag += " " + Math.round(a.stopped_s) + "s";
    g.fillText(tag, cx + 8, cy + 10);
  }});
}}
function busy() {{
  const el = document.activeElement;
  return (el && el.closest && el.closest("#panel form"))
    || document.querySelector("#panel input[type=checkbox]:checked");
}}
async function poll() {{
  try {{
    S = await (await fetch("/status.json")).json();
    if (!busy()) document.getElementById("panel").innerHTML = await (await fetch("/panel")).text();
    draw();
  }} catch (e) {{}}
}}
(async () => {{ try {{ L = await (await fetch("/layout.json")).json(); fit(); }} catch (e) {{}}
  poll(); setInterval(poll, 1000); }})();
</script>"""


def _clock(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}"


def render_panel(s):
    e = html.escape
    agv_rows = []
    for a, v in s["agvs"].items():
        stopped = ""
        if v.get("stopped_s") is not None:
            cls = "bad" if v["on_lane"] and v["stopped_s"] > 90 else "warn" if v["stopped_s"] > 90 else ""
            stopped = f"<span class={cls}>{_clock(v['stopped_s'])}" + (" on the lane" if v["on_lane"] else "")
            stopped += "</span>"
            if v.get("info"):
                stopped += f"<br><small>{e('; '.join(v['info']))}</small>"
        agv_rows.append(
            f"<tr><td>{e(a)}<td>{'' if v['heard_s'] is None else str(v['heard_s']) + ' s'}"
            f"<td>{e(v['connection'])}<td>{e(v['order'])}<td>{e(v['last_node'])}<td>{v['driving']}"
            f"<td>{stopped}<td>{e(v['mode'])}<td class=bad>{e(', '.join(v['errors']))}</tr>"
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
    st = s.get("stats") or {}
    stats = ""
    if st:
        stats = f"Jobs done <b>{st['jobs_done']}</b>, late calls <b>{st['late_calls']}</b>"
        if st.get("call_to_home_min") is not None:
            stats += f", call to HOME <b>{st['call_to_home_min']} min</b> (last 30)"
        if st.get("time_scale", 1) != 1:
            stats += (
                f". <span class=warn>Simulation clock x{st['time_scale']:g}: {_clock(st['clock_s'])}</span>"
            )
    return PANEL.format(
        critical=critical,
        orders="SENT" if s["send_orders"] else "NOT sent (send_orders false)",
        stats=stats,
        agvs="".join(agv_rows),
        home=e(", ".join(d["home_queue"])),
        calls=calls,
        call_buttons=btn,
        jobs=jobs,
        zones="".join(rows),
        waiting=waiting,
        log=e("\n".join(reversed(s["log"]))),
    )


def render(s):
    return PAGE.format(panel=render_panel(s))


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
            elif self.path == "/layout.json":
                self._send(200, json.dumps(lay.layout()), "application/json")
            elif self.path == "/panel":
                self._send(200, render_panel(snapshot["status"]), "text/html; charset=utf-8")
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
    scale = float(cfg.get("time_scale", 1.0))  # simulation only (fleet/live_sim.py); 1 on the plant
    t0 = time.monotonic()

    def clock():
        return (time.monotonic() - t0) * scale

    st = Station(cfg, link, clock())
    snapshot = {"status": st.status(clock())}
    serve(int(cfg.get("http_port", 8090)), inbox, snapshot)
    st.note("info", f"web page on port {cfg.get('http_port', 8090)}")
    try:
        while True:
            now = clock()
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
            time.sleep(0.1 / max(scale, 1.0))  # 0.1 s of station time per pass, also when simulating fast
    except KeyboardInterrupt:
        pass
    finally:
        link.stop()


if __name__ == "__main__":
    main()
