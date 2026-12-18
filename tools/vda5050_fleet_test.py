#!/usr/bin/env python3
"""
VDA 5050 test fleet manager (master control) for AGV KIM2A
==========================================================
A small web page to try the AGV's VDA 5050 link without a real fleet manager:
lists every AGV on the broker, shows its state, and sends orders (go to a
line or the main loop) and instant actions (pause / resume / cancel). With
TRAFFIC on it is also a simple traffic manager (tools/fleet_traffic.py): one
AGV at a time through each merge, priority rule on the page.

    pip install paho-mqtt flask
    python3 tools/vda5050_fleet_test.py --broker 192.168.1.50      # broker IP (the AGV PC if Mosquitto runs there)
    open http://localhost:8090

    --merges 1,3    merges whose traffic tags are laid (00Ek, 01Ek, 00Fk); default 1
    --virtual 1     also start 1 virtual AGV (tools/vda5050_virtual_agv.py) to test
                    traffic with only one real AGV
    --routes f.json own node lists per line: {"point_1": ["0000", ...], "main": [...]}

Order it sends for a line with traffic tags: <AGV's last node or 0000> -> for
each laid merge k: 01Ek 00Fk (main line) or 00Ek 00Fk (its own branch) -> 0000,
released up to the first wait tag. A line whose merge has no tags yet gets the
node "point_n" (names the line). TRAFFIC off: everything released at once.
"""
import argparse
import atexit
import itertools
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, request

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--broker", default="127.0.0.1")
ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--interface", default="uagv")
ap.add_argument("--web", type=int, default=8090, help="web page port")
ap.add_argument("--profile", default=os.path.join(HERE, "..", "profiles", "agv1_kim.json"))
ap.add_argument("--merges", default="1", help="merges with traffic tags laid, e.g. 1,3 (empty = none)")
ap.add_argument("--virtual", type=int, default=0, help="start N virtual AGVs (VIRTUAL-1 ...)")
ap.add_argument("--routes", default=None, help="JSON file with node lists per line")
ap.add_argument("--rule", default="main", choices=("main", "fifo", "branch", "agv"),
                help="priority at a merge (default main: main-line AGV first)")
args = ap.parse_args()

sys.path.insert(0, HERE)
from fleet_traffic import TrafficManager, build_route  # noqa: E402

MERGES = sorted({int(x) for x in args.merges.replace(" ", "").split(",") if x})
ROUTES = json.load(open(args.routes)) if args.routes else None
tm = TrafficManager(rule=args.rule)

# lines: point_n -> (name, C-tag) from the AGV profile
prof = json.load(open(args.profile))
names = prof.get("cabang_names", {}) or {}
LINES = {}                # point_n -> (name, [tags of that line, e.g. fork tag 00AA, C-tag 00C1])
for s in prof.get("sequences", []):
    t = s.get("trigger", {})
    if t.get("type") == "rfid" and t.get("requires_target"):
        p = t["requires_target"]
        e = LINES.setdefault(p, [names.get(p) or p.replace("point_", "CABANG "), []])
        if t["rfid_tag"] not in e[1]:
            e[1].append(t["rfid_tag"])
LINES = {p: (n, sorted(tags)) for p, (n, tags) in
         sorted(LINES.items(), key=lambda kv: int(kv[0].split("_")[1]) if kv[0].split("_")[-1].isdigit() else 99)}

agvs = {}                 # "MANUFACTURER/SERIAL" -> {"state", "connection", "factsheet", "t"}
log = []
lock = threading.Lock()
hid = itertools.count(1)


def note(text):
    with lock:
        log.append(time.strftime("%H:%M:%S ") + text)
        del log[:-60]


def on_message(c, u, m):
    parts = m.topic.split("/")
    if len(parts) != 5:
        return
    _, _, man, serial, topic = parts
    try:
        d = json.loads(m.payload)
    except ValueError:
        return
    key = f"{man}/{serial}"
    with lock:
        a = agvs.setdefault(key, {"state": None, "connection": None, "factsheet": None, "t": 0})
        if topic in ("state", "connection", "factsheet"):
            a[topic] = d
            a["t"] = time.time()
    if topic == "connection":
        note(f"{key} connection {d.get('connectionState')}")


try:
    cli = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="vda5050_fleet_test")
except AttributeError:
    cli = mqtt.Client(client_id="vda5050_fleet_test")
cli.on_message = on_message
cli.on_connect = lambda c, *a: (c.subscribe(f"{args.interface}/v2/+/+/#"), note(f"connected to {args.broker}:{args.port}"))
cli.connect_async(args.broker, args.port, keepalive=30)
cli.loop_start()


def send(key, topic, body):
    man, serial = key.split("/", 1)
    msg = {"headerId": next(hid),
           "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
           "version": "2.0.0", "manufacturer": man, "serialNumber": serial, **body}
    cli.publish(f"{args.interface}/v2/{man}/{serial}/{topic}", json.dumps(msg))
    return msg


app = Flask(__name__)


@app.get("/api/agvs")
def api_agvs():
    with lock:
        return jsonify({"agvs": agvs, "log": log[-25:], "lines": LINES, "broker": f"{args.broker}:{args.port}",
                        "traffic": {"enabled": tm.enabled, "rule": tm.rule, "merges": MERGES, "zones": tm.zones(),
                                    "priority": tm.priority}})


@app.post("/api/order")
def api_order():
    d = request.get_json(force=True)
    key, line = d["agv"], d["line"]
    if line != "main" and line not in LINES:
        return jsonify({"ok": False, "error": "unknown line"}), 400
    st = (agvs.get(key) or {}).get("state") or {}
    start = st.get("lastNodeId") or "0000"
    if MERGES or ROUTES:
        tags = build_route(None if line == "main" else line, MERGES, start, ROUTES)
    else:                                   # no traffic tags: the line's fork / C-tag as before
        tags = [start] + ([] if line == "main" else LINES[line][1]) + ["0000"]
    oid = "order-" + time.strftime("%H%M%S")
    with lock:
        body = tm.new_order(key, oid, tags)
    send(key, "order", body)
    rel = [n["nodeId"] for n in body["nodes"] if n["released"]]
    note(f"{key} ORDER {oid}: {' -> '.join(tags)} ({'main loop' if line == 'main' else LINES[line][0]})"
         + (f", released up to {rel[-1]}" if len(rel) < len(tags) else ""))
    return jsonify({"ok": True, "orderId": oid})


@app.post("/api/traffic")
def api_traffic():
    d = request.get_json(force=True)
    with lock:
        if "enabled" in d:
            tm.enabled = bool(d["enabled"])
            log.append(time.strftime("%H:%M:%S ") + f"TRAFFIC {'ON' if tm.enabled else 'OFF'}")
        if d.get("rule") in tm.RULES:
            tm.rule = d["rule"]
        for k, v in (d.get("priority") or {}).items():
            tm.priority[k] = int(v)
    return jsonify({"ok": True})


def traffic_loop():
    while True:
        time.sleep(0.5)
        with lock:
            states = {k: a.get("state") for k, a in agvs.items()
                      if (a.get("connection") or {}).get("connectionState") == "ONLINE"}
            todo = tm.tick(states)
            notes, tm.notes = tm.notes, []
        for key, body in todo:
            send(key, "order", body)
        for n in notes:
            note("TRAFFIC " + n)


@app.post("/api/instant")
def api_instant():
    d = request.get_json(force=True)
    aid = f"{d['type']}-{time.strftime('%H%M%S')}"
    send(d["agv"], "instantActions", {"actions": [{"actionId": aid, "actionType": d["type"],
                                                   "blockingType": "HARD", "actionParameters": []}]})
    note(f"{d['agv']} {d['type']}")
    return jsonify({"ok": True})


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>VDA 5050 test fleet</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{font-family:Consolas,"Courier New",monospace;background:#008080;margin:0;padding:14px;color:#000}
.win{background:#c0c0c0;border:2px outset #fff;margin-bottom:14px;max-width:980px}
.tb{background:#000080;color:#fff;font-weight:bold;padding:6px 10px;display:flex;justify-content:space-between}
.in{padding:10px}
table{border-collapse:collapse;width:100%;background:#fff}
td{border:1px solid #808080;padding:4px 8px;vertical-align:top;font-size:14px}
td:first-child{width:190px;font-weight:bold;background:#e8e8e8}
button,select{font:inherit;font-weight:bold;padding:8px 14px;border:2px outset #fff;background:#c0c0c0;cursor:pointer;margin:4px 4px 0 0}
button:active{border-style:inset}.go{background:#008000;color:#fff}.stop{background:#a00000;color:#fff}
.ok{color:#006000;font-weight:bold}.bad{color:#c00000;font-weight:bold}.mut{color:#606060}
#log{background:#000;color:#40ff40;font-size:13px;padding:8px;height:170px;overflow:auto;white-space:pre}
</style></head><body>
<div class="win"><div class="tb"><span>VDA 5050 TEST FLEET MANAGER</span><span id="broker"></span></div>
<div class="in" id="agvs">waiting for AGVs on the broker...</div></div>
<div class="win"><div class="tb"><span>TRAFFIC</span><span id="tr-m"></span></div><div class="in">
<label><input type="checkbox" id="tr-on" onchange="post('/api/traffic',{enabled:this.checked})"> traffic control (one AGV per merge zone)</label>
&nbsp; Priority: <select id="tr-rule" onchange="post('/api/traffic',{rule:this.value})">
<option value="main">main line first</option><option value="fifo">first come first served</option>
<option value="branch">branch first</option><option value="agv">AGV priority number</option></select>
<div id="tr-z" style="margin-top:8px"></div></div></div>
<div class="win"><div class="tb"><span>LOG</span></div><div class="in"><div id="log"></div></div></div>
<script>
let lines = {}, built = {};
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function post(u,b){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})}
function order(k){post('/api/order',{agv:k,line:document.getElementById('ln-'+k).value})}
function inst(k,t){post('/api/instant',{agv:k,type:t})}
function prio(k,v){const p={};p[k]=v;post('/api/traffic',{priority:p})}
function traffic(t){
  document.getElementById('tr-m').textContent='merges with tags: '+(t.merges.length?t.merges.join(', '):'none');
  const on=document.getElementById('tr-on'); if(document.activeElement!==on) on.checked=t.enabled;
  const r=document.getElementById('tr-rule'); if(document.activeElement!==r) r.value=t.rule;
  document.getElementById('tr-z').innerHTML=t.zones.length?'<table>'+t.zones.map(z=>'<tr><td>Zone '+z.zone+'</td><td>'+
    (z.holder?'<span class="bad">LOCKED by '+esc(z.holder)+'</span>':'<span class="ok">FREE</span>')+
    (z.waiting.length?' · waiting: '+esc(z.waiting.join(', ')):'')+'</td></tr>').join('')+'</table>':'<span class="mut">no AGV in or asking for a zone</span>';
}
function table(k,a){
  const s=a.state||{}, c=(a.connection||{}).connectionState||'?';
  const info=(s.informations||[]).map(i=>i.infoType+': '+i.infoDescription).join(' · ');
  const errs=(s.errors||[]).map(e=>'<span class="'+(e.errorLevel=='FATAL'?'bad':'')+'">'+esc(e.errorLevel+' '+e.errorType+': '+e.errorDescription)+'</span>').join('<br>')||'<span class="ok">none</span>';
  const acts=(s.actionStates||[]).slice(-5).map(x=>esc(x.actionType+' '+x.actionStatus+(x.resultDescription?' ('+x.resultDescription+')':''))).join('<br>')||'—';
  const nodes=(s.nodeStates||[]).map(n=>n.released?'<b>'+esc(n.nodeId)+'</b>':'<span class="mut">'+esc(n.nodeId)+'</span>').join(' → ')||'<span class="mut">none (idle / finished)</span>';
  const wr=(s.informations||[]).find(i=>i.infoType=='waitingForRelease');
  document.getElementById('cn-'+k).textContent=c;
  document.getElementById('cn-'+k).className=c=='ONLINE'?'':'bad';
  return '<table><tr><td>Mode / info</td><td>'+esc(s.operatingMode||'?')+' · '+esc(info)+'</td></tr>'+
   '<tr><td>Driving / paused</td><td>'+(s.driving?'<span class="ok">DRIVING</span>':'stopped')+(wr?' · <span class="bad">WAITING FOR RELEASE</span>':'')+(s.paused?' · <span class="bad">PAUSED</span>':'')+(s.safetyState&&s.safetyState.eStop!='NONE'?' · <span class="bad">E-STOP</span>':'')+'</td></tr>'+
   '<tr><td>Order</td><td>'+esc(s.orderId||'—')+' / update '+esc(s.orderUpdateId??'')+'</td></tr>'+
   '<tr><td>Last tag (node)</td><td><b>'+esc(s.lastNodeId||'—')+'</b> (seq '+esc(s.lastNodeSequenceId??'')+')</td></tr>'+
   '<tr><td>Nodes to go</td><td>'+nodes+' <span class="mut">(bold = released)</span></td></tr>'+
   '<tr><td>Errors</td><td>'+errs+'</td></tr><tr><td>Last actions</td><td>'+acts+'</td></tr></table>';
}
function build(k){
  const opts='<option value="main">Main loop (no line)</option>'+Object.entries(lines).map(([p,v])=>'<option value="'+p+'">'+esc(v[0])+' ('+v[1].join(', ')+')</option>').join('');
  const d=document.createElement('div');
  d.className='win'; d.style.margin='0 0 10px';
  d.innerHTML='<div class="tb"><span>'+esc(k)+'</span><span id="cn-'+k+'"></span></div><div class="in"><div id="tb-'+k+'"></div>'+
   '<div style="margin-top:8px">Line: <select id="ln-'+k+'">'+opts+'</select><button class="go" onclick="order(\''+k+'\')">SEND ORDER</button>'+
   '<button onclick="inst(\''+k+'\',\'startPause\')">PAUSE</button><button onclick="inst(\''+k+'\',\'stopPause\')">RESUME</button>'+
   '<button class="stop" onclick="inst(\''+k+'\',\'cancelOrder\')">CANCEL ORDER</button>'+
   ' Priority no.: <input id="pr-'+k+'" type="number" value="0" style="width:60px;font:inherit" onchange="prio(\''+k+'\',this.value)"></div></div>';
  const box=document.getElementById('agvs');
  if(!Object.keys(built).length) box.innerHTML='';
  box.appendChild(d); built[k]=true;
}
function tick(){fetch('/api/agvs').then(r=>r.json()).then(d=>{
  lines=d.lines; document.getElementById('broker').textContent='broker '+d.broker; traffic(d.traffic);
  Object.keys(d.agvs).sort().forEach(k=>{
    if(!built[k]) build(k);
    document.getElementById('tb-'+k).innerHTML=table(k,d.agvs[k]);
  });
  const lg=document.getElementById('log'); lg.textContent=d.log.join('\n'); lg.scrollTop=1e9;
}).catch(()=>{})}
tick(); setInterval(tick,700);
</script></body></html>"""


@app.get("/")
def index():
    return PAGE


if __name__ == "__main__":
    print(f"VDA 5050 test fleet: broker {args.broker}:{args.port}, web http://localhost:{args.web}  "
          f"({len(LINES)} lines from {os.path.basename(args.profile)}; merges with traffic tags: "
          f"{', '.join(map(str, MERGES)) or 'none'}; priority {tm.rule})")
    threading.Thread(target=traffic_loop, daemon=True).start()
    procs = []
    for i in range(1, args.virtual + 1):
        procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "vda5050_virtual_agv.py"),
                                       "--broker", args.broker, "--port", str(args.port),
                                       "--interface", args.interface, "--serial", f"VIRTUAL-{i}"]))
        print(f"started virtual AGV VIRTUAL-{i}")
    atexit.register(lambda: [p.terminate() for p in procs])
    app.run(host="0.0.0.0", port=args.web, threaded=True)
