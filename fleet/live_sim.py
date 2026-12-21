"""Live simulation of the Goodyear system: the REAL main station, three virtual AGVs, real MQTT.

    pip install paho-mqtt
    python3 -m fleet.live_sim                       # x10 speed, operator 45-180 s, calls at proposal rates
    python3 -m fleet.live_sim --operator manual     # you press Start for every AGV at its line
    python3 -m fleet.live_sim --calls manual        # you press the call buttons on the station page
    python3 -m fleet.live_sim --speed 1             # real time

Then open
    http://localhost:8090   the main station page, exactly as on the plant (map, zones, calls, jobs, log)
    http://localhost:8091   the floor: what each AGV is doing, Start buttons, the operator and call modes

What runs:
  * an MQTT broker: the one already listening on --broker (Mosquitto, for example), else a small built-in
    one (fleet/mini_broker.py) on 127.0.0.1:1883;
  * the station, as its own process: `python3 -m fleet.station` with send_orders on and a fresh state
    folder, so it hands out real VDA 5050 orders and zone grants;
  * three virtual AGVs (fleet/virtual_agv.py), each with its own MQTT session;
  * the lines: calls at the proposal's rates (as the line call buttons would), sent to the station page.

--speed makes the station's clock and the floor run faster together (the station's config gets
time_scale); the station's timings (5 s fresh grant, 60 s link gap, ...) scale with it, so the logic is the
same as at x1. Stop with Ctrl+C.
"""

from __future__ import annotations

import argparse
import collections
import html
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fleet import goodyear as gy
from fleet import layout as lay
from fleet.virtual_agv import PahoAgvLink, VirtualFleet

DT = 0.1  # floor step, simulated seconds


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def call_plan(cap, hours, seed, jitter=0.25):
    """[(sim time s, line)]: every line calls once per lorry, at the proposal's loops per day."""
    rnd = random.Random(seed)
    out = []
    for line, (_ct, loops) in gy.LINES.items():
        every = 1260 * 60 / loops * cap / 12
        t = rnd.uniform(0, every)
        while t < hours * 3600:
            out.append((t, line))
            t += every * rnd.uniform(1 - jitter, 1 + jitter)
    return sorted(out)


class Lines:
    """The line call buttons: POSTs to the station page, as a call button box would."""

    def __init__(self, station_url, plan, auto):
        self.url, self.plan, self.auto = station_url, plan, auto
        self.i = 0
        self.sent = collections.Counter()

    def tick(self, now):
        while self.i < len(self.plan) and self.plan[self.i][0] <= now:
            line = self.plan[self.i][1]
            self.i += 1
            if self.auto:
                self.call(line)

    def call(self, line):
        data = urllib.parse.urlencode({"cmd": "call", "line": line}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request(self.url + "/cmd", data=data), timeout=3).read()
            self.sent[line] += 1
        except OSError:
            pass


FLOOR = """<!doctype html><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Goodyear floor (simulation)</title><style>
body{{font:14px system-ui,sans-serif;margin:16px;color:#1b2430}} h1{{font-size:18px}}
table{{border-collapse:collapse}} td,th{{border:1px solid #cfd6df;padding:4px 8px;text-align:left}}
th{{background:#1b3a5c;color:#fff}} .bad{{color:#a1271b;font-weight:600}}
.warn{{color:#a15c00;font-weight:600}}
button{{font-size:14px;padding:4px 12px}} form{{display:inline}}
pre{{background:#f3f4f6;padding:8px;font-size:12px}}
</style><h1>Goodyear floor - simulation</h1><div id=b>{body}</div>
<script>setInterval(async()=>{{try{{const r=await fetch('/body');
document.getElementById('b').innerHTML=await r.text();}}catch(e){{}}}},1000)</script>"""


def _clock(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}"


def floor_body(fleet, lines, args, station_url):
    e = html.escape
    lane = set(lay.lane_docks())
    rows = []
    for a in fleet.agvs:
        what = {
            "home": "at HOME",
            "queue": "moving up at HOME",
            "drive": "driving",
            "follow": "following (scanner)",
            "gate": "waiting at a zone edge",
            "hook": "hooking the empty lorry",
            "paint": "dropping at paint",
            "swap": "at the line: unhitch, operator hitch + Start",
            "stop": "stopped",
        }.get(a.status, a.status)
        if a.pending:
            what = f"order for {a.pending[0]}: moving to the front slot"
        timer, btn = "", ""
        if a.stop_since is not None:
            t = fleet.now - a.stop_since
            cls = "bad" if a.line in lane and t > 90 else "warn" if t > 90 else ""
            timer = f"<span class={cls}>{_clock(t)}</span>"
            if a.stop_label == "swap" and a.line in lane:
                timer += " <span class=bad>blocking the lane</span>"
        if a.dwell > 0 and a.stop_label == "swap":
            if a.operator_due is not None:
                timer += (
                    f"<br><small>operator presses Start in {max(0, a.operator_due - fleet.now):.0f} s</small>"
                )
            btn = (
                f"<form method=post action=/start><input type=hidden name=agv value={a.name}>"
                f"<button>Start {a.name}</button></form>"
            )
        rows.append(
            f"<tr><td><b>{a.name}</b><td>{e(a.line or '')}<td>{e(what)}<td>{timer}<td>{btn}"
            f"<td>{'lorry' if a.lorry else ''}</tr>"
        )
    op = (
        "manual (press Start)"
        if fleet.operator is None
        else f"{fleet.operator[0]:.0f}-{fleet.operator[1]:.0f} s random"
    )
    viol = (
        f"<span class=bad>{len(fleet.violations)}: {e(str(fleet.violations[-1]))}</span>"
        if fleet.violations
        else "<span>0</span>"
    )
    calls_btn = "".join(
        f"<form method=post action=/call><input type=hidden name=line value='{e(ln)}'>"
        f"<button>{e(ln)}</button></form> "
        for ln in gy.LINES
    )
    toggle = (
        f"<form method=post action=/mode><input type=hidden name=what value=calls>"
        f"<button>{'Stop' if lines.auto else 'Start'} the automatic calls</button></form> "
        f"<form method=post action=/mode><input type=hidden name=what value=operator>"
        f"<button>Switch the operator to "
        f"{'automatic' if fleet.operator is None else 'manual (Start buttons)'}"
        f"</button></form>"
    )
    return (
        f"<p>Simulated time <b>{_clock(fleet.now)}</b> at x{args.speed:g}. Speed {args.v} m/s, "
        f"{args.cap}-tyre lorries. Operator at the line: <b>{op}</b>. "
        f"Calls: <b>{'automatic' if lines.auto else 'manual'}</b>"
        f" ({sum(lines.sent.values())} sent). Collisions / zone violations: {viol}.</p>"
        f"<p>Station page: <a href='{station_url}' target=_blank>{station_url}</a></p>"
        f"<table><tr><th>AGV<th>line<th>doing<th>stopped<th>operator<th>load</tr>{''.join(rows)}</table>"
        f"<p>{toggle}</p><p>Call a line now: {calls_btn}</p>"
        f"<pre>{e(chr(10).join(reversed(fleet.log)))}</pre>"
    )


def serve_floor(port, fleet, lines, args, station_url):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, body):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            with fleet.lock:
                body = floor_body(fleet, lines, args, station_url)
            self._send(body if self.path == "/body" else FLOOR.format(body=body))

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode()).items()}
            with fleet.lock:
                if self.path == "/start" and form.get("agv") in fleet.by:
                    if fleet.by[form["agv"]].press_start():
                        fleet.note(f"{form['agv']}: Start pressed (floor page)")
                elif self.path == "/mode" and form.get("what") == "calls":
                    lines.auto = not lines.auto
                elif self.path == "/mode" and form.get("what") == "operator":
                    fleet.operator = tuple(args.operator_range) if fleet.operator is None else None
            if self.path == "/call" and form.get("line") in gy.LINES:
                lines.call(form["line"])
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def parse_operator(text):
    if text == "manual":
        return None
    lo, _, hi = text.partition("-")
    return (float(lo), float(hi or lo))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--speed", type=float, default=10.0, help="simulated seconds per real second")
    ap.add_argument("--operator", default="45-180", help="'lo-hi' seconds at the line, or 'manual'")
    ap.add_argument("--calls", choices=("auto", "manual"), default="auto")
    ap.add_argument("--v", type=float, default=0.7, help="average AGV speed m/s")
    ap.add_argument("--cap", type=int, default=12, choices=(12, 16), help="tyres per lorry")
    ap.add_argument("--hours", type=float, default=21.0, help="stop after this much simulated time")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--broker", default="127.0.0.1:1883")
    ap.add_argument("--station-port", type=int, default=8090)
    ap.add_argument("--floor-port", type=int, default=8091)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if not 0 < args.speed <= 50:
        ap.error("--speed must be above 0 and at most 50")
    operator = parse_operator(args.operator)
    args.operator_range = operator or (45.0, 180.0)

    host, _, port = args.broker.partition(":")
    port = int(port or 1883)
    if port_open(host, port):
        print(f"using the MQTT broker already on {host}:{port}")
    else:
        from fleet import mini_broker  # noqa: PLC0415

        mini_broker.run_in_thread(host, port)
        print(f"started the built-in MQTT broker on {host}:{port}")

    tmp = tempfile.mkdtemp(prefix="goodyear-live-")
    cfg = {
        "broker_host": host,
        "broker_port": port,
        "manufacturer": "gvi",
        "agvs": ["agv1", "agv2", "agv3"],
        "http_port": args.station_port,
        "send_orders": True,
        "state_dir": os.path.join(tmp, "station"),
        "client_id": "goodyear-station-sim",
        "time_scale": args.speed,
    }
    cfg_path = os.path.join(tmp, "station.json")
    with open(cfg_path, "w") as fh:
        json.dump(cfg, fh, indent=1)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    log_path = os.path.join(tmp, "station.log")
    station = subprocess.Popen(
        [sys.executable, "-m", "fleet.station", "--config", cfg_path],
        cwd=here,
        stdout=open(log_path, "w"),
        stderr=subprocess.STDOUT,
    )
    station_url = f"http://localhost:{args.station_port}"
    for _ in range(50):
        if port_open("127.0.0.1", args.station_port) or station.poll() is not None:
            break
        time.sleep(0.1)
    if station.poll() is not None:
        print(open(log_path).read())
        sys.exit("the station did not start")
    print(f"station running (log {log_path})")

    fleet = VirtualFleet(v=args.v, operator=operator, seed=args.seed)
    links = [PahoAgvLink(a, fleet, host, port) for a in fleet.agvs]
    for a, link in zip(fleet.agvs, links, strict=True):
        a.link = link
    lines = Lines(station_url, call_plan(args.cap, args.hours, args.seed), args.calls == "auto")
    serve_floor(args.floor_port, fleet, lines, args, station_url)
    floor_url = f"http://localhost:{args.floor_port}"
    print(f"station page {station_url}\nfloor page   {floor_url}\nCtrl+C to stop")
    if not args.no_browser:
        webbrowser.open(station_url)
        webbrowser.open(floor_url)

    t0 = time.monotonic()
    next_report = 3600.0
    lag_warned = False
    try:
        while fleet.now < args.hours * 3600 and station.poll() is None:
            target = (time.monotonic() - t0) * args.speed
            steps = 0
            while fleet.now < target and steps < 400:
                with fleet.lock:
                    fleet.step(DT)
                lines.tick(fleet.now)
                steps += 1
            if target - fleet.now > 5.0 and not lag_warned:  # the station's clock runs on regardless
                lag_warned = True
                print(
                    f"WARNING: this computer cannot keep up with x{args.speed:g}: the AGVs fall behind the "
                    "station's clock. Use a lower --speed.",
                    flush=True,
                )
            if fleet.now >= next_report:
                next_report += 3600.0
                report(station_url, fleet)
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        report(station_url, fleet)
        for link in links:
            link.stop()
        station.terminate()
        station.wait(5)


def report(station_url, fleet):
    try:
        doc = json.loads(urllib.request.urlopen(station_url + "/status.json", timeout=3).read())
        st = doc["stats"]
        cycle = doc["zones"].get("deadlock")
        print(
            f"{_clock(fleet.now)}  jobs done {st['jobs_done']}  late calls {st['late_calls']}  "
            f"call to HOME {st['call_to_home_min']} min  violations {len(fleet.violations)}"
            + (f"  WAIT-FOR CYCLE {' -> '.join(cycle)}" if cycle else ""),
            flush=True,
        )
    except (OSError, ValueError, KeyError):
        pass


if __name__ == "__main__":
    main()
