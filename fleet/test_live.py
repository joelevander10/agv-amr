"""The live simulation's parts: the virtual AGVs against the real Station over a loop-back link (no
broker, simulated clock), and the built-in MQTT broker with paho.

    python3 -m fleet.test_live
"""

from __future__ import annotations

import json
import socket
import tempfile
import threading
import time

from fleet import goodyear as gy
from fleet.live_sim import call_plan
from fleet.station import Station
from fleet.virtual_agv import VirtualFleet


class _ToFleet:
    def __init__(self, fleet):
        self.fleet = fleet

    def publish(self, topic, body):
        parts = topic.split("/")
        self.fleet.inbox.append((parts[3], parts[4], json.dumps(body).encode()))


class _ToStation:
    def __init__(self, box, outage=None):
        self.box, self.outage = box, outage

    def publish(self, topic, body):
        if self.outage is None or not self.outage(topic):
            self.box.append((topic, json.dumps(body)))


def wifi_outages(fleet, seed, every_s=600.0, lo=3.0, hi=12.0):
    """Each AGV's states are lost for lo..hi s, about once per every_s (Wi-Fi drops)."""
    import random

    rnd = random.Random(seed)
    until = {}

    def lost(topic):
        agv = topic.split("/")[3]
        if fleet.now < until.get(agv, -1.0):
            return True
        if rnd.random() < 0.1 / every_s:  # one chance per 0.1 s step
            until[agv] = fleet.now + rnd.uniform(lo, hi)
            return True
        return False

    return lost


def _run(hours, operator=(45.0, 180.0), cap=12, seed=1, press=None, wifi=False):
    with tempfile.TemporaryDirectory() as tmp:
        cfg = {"agvs": ["agv1", "agv2", "agv3"], "send_orders": True, "state_dir": tmp}
        fleet = VirtualFleet(operator=operator, seed=seed)
        st = Station(cfg, _ToFleet(fleet), 0.0)
        box = []
        outage = wifi_outages(fleet, seed) if wifi else None
        for a in fleet.agvs:
            a.link = _ToStation(box, outage)
        plan, i, now, dt = call_plan(cap, hours, seed), 0, 0.0, 0.1
        while now < hours * 3600:
            while i < len(plan) and plan[i][0] <= now:
                st.command("call", {"line": plan[i][1]}, now)
                i += 1
            fleet.step(dt)
            if press:
                press(fleet)
            while box:
                topic, payload = box.pop(0)
                st.on_message(topic, payload, now)
            st.step(now)
            now += dt
        return st, fleet


def test_virtual_agvs_run_jobs_through_the_real_station():
    st, fleet = _run(1.5)
    s = st.status(fleet.now)
    assert s["stats"]["jobs_done"] >= 20, s["stats"]
    assert not fleet.violations, fleet.violations[:3]
    assert not st.za.deadlock() and not s["zones"]["critical"]
    log = "\n".join(st.log)
    assert "refused" not in log and "dropped" not in log and "never taken up" not in log, log
    # every AGV worked, and the station drew them on the layout
    assert all(v["pos"] is not None for v in s["agvs"].values())
    assert {j[0] for j in st.disp.done} >= {"VMI1", "VMI2"}


def test_short_wifi_drops_do_not_lock_the_fleet():
    st, fleet = _run(3.0, wifi=True, seed=4)
    s = st.status(fleet.now)
    assert s["stats"]["jobs_done"] >= 50, s["stats"]
    assert not fleet.violations and not st.za.deadlock() and not s["zones"]["critical"]
    assert not any(a.blocked_for > 600 for a in fleet.agvs), [(a.name, a.blocked_for) for a in fleet.agvs]


def test_without_start_the_agv_waits_at_the_line_and_the_station_shows_it():
    pressed = []

    def press(fleet):  # nobody presses Start for the first 10 min
        if fleet.now > 600 and not pressed:
            for a in fleet.agvs:
                if a.press_start():
                    pressed.append(a.name)

    st, fleet = _run(0.3, operator=None, press=press)
    assert pressed, "an AGV should have been waiting for Start"
    assert not fleet.violations


def test_an_agv_waiting_for_start_in_a_branch_holds_only_its_branch():
    """While the operator hitches the trolley, the main line past the branch exit stays free: the AGV asks
    for that merge when it leaves the dock (as amr_line trip_route.release_zones does), not on the way in."""
    held = {}

    def watch(fleet):
        for a in fleet.agvs:
            if a.dwell > 0 and a.stop_label == "swap":
                if a.line.startswith("VMI"):
                    held.setdefault(a.line, set()).update(
                        z for z, h in watch.st.za.holders.items() if h["agv"] == a.name
                    )
                if fleet.now - a.stop_since > 300:  # the operator comes after 5 min
                    a.press_start()

    import fleet.station as fs

    orig = fs.Station.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        watch.st = self

    fs.Station.__init__ = init
    try:
        _run(2.0, operator=None, press=watch, seed=2)
    finally:
        fs.Station.__init__ = orig
    assert held, "no AGV waited at a VMI dock"
    for line, zones in held.items():
        assert zones == {"BR-" + line.replace("VMI", "V")}, (line, zones)


def test_an_order_for_an_agv_not_at_the_front_is_refused():
    fleet = VirtualFleet()
    back = fleet.agvs[2]
    order = {
        "orderId": "B4-1",
        "orderUpdateId": 0,
        "nodes": [{"nodeId": n} for n in (gy.HOME_NODE, gy.dock_node("B4"), gy.PAINT_NODE, gy.HOME_NODE)],
    }
    back.on_order(order, 0.0)
    st = back.vda_state(0.0)
    assert st["errors"] and st["errors"][0]["errorReferences"][0]["referenceValue"] == "B4-1"
    assert not back.pending
    front = fleet.agvs[0]
    front.on_order(order, 0.0)
    assert front.pending == ("B4", "B4-1") and not front.vda_state(0.0)["errors"]


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_built_in_broker_routes_retains_and_sends_the_last_will():
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print("    (paho-mqtt not installed: broker test skipped)")
        return
    from fleet import mini_broker

    port = _free_port()
    mini_broker.run_in_thread("127.0.0.1", port)
    got, ev = [], threading.Event()

    def client(cid, **kw):
        c = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id=cid, protocol=mqtt.MQTTv311
        )
        if "will" in kw:
            c.will_set(*kw["will"], qos=1, retain=True)
        c.connect("127.0.0.1", port, keepalive=5)
        c.loop_start()
        return c

    agv = client("a", will=("vda5050/v3/gvi/agv1/connection", b"BROKEN"))
    agv.publish("vda5050/v3/gvi/agv1/connection", b"ONLINE", qos=1, retain=True).wait_for_publish(2)
    st = client("s")
    st.on_message = lambda _c, _u, m: (got.append((m.topic, bytes(m.payload))), ev.set())
    st.subscribe([("vda5050/v3/gvi/+/connection", 1), ("vda5050/v3/gvi/+/state", 0)])
    assert ev.wait(2) and got[0] == ("vda5050/v3/gvi/agv1/connection", b"ONLINE")  # retained
    agv.publish("vda5050/v3/gvi/agv1/state", b"{}")
    agv.publish("vda5050/v3/other/agv1/state", b"{}")  # not subscribed
    time.sleep(0.3)
    assert ("vda5050/v3/gvi/agv1/state", b"{}") in got and len(got) == 2
    agv._sock.close()  # the AGV drops off without DISCONNECT: its will goes out  # noqa: SLF001
    agv.loop_stop()
    deadline = time.time() + 3
    while time.time() < deadline and got[-1][1] != b"BROKEN":
        time.sleep(0.05)
    assert got[-1] == ("vda5050/v3/gvi/agv1/connection", b"BROKEN")
    st.loop_stop()
    st.disconnect()


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        fn()
        print(f"ok  {name}")
    print(f"{len(tests)} tests passed")
