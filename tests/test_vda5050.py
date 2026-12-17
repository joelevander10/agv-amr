"""VDA 5050 2.0.0 AGV side, against a real Mosquitto broker (skipped if not installed)."""
import asyncio
import json
import shutil
import socket
import subprocess
import time

import pytest

import config
from core import vda5050 as vda
from state import AMRState

mqtt = pytest.importorskip("paho.mqtt.client")
pytestmark = pytest.mark.skipif(shutil.which("mosquitto") is None, reason="mosquitto not installed")


@pytest.fixture
def broker(monkeypatch):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    p = subprocess.Popen(["mosquitto", "-p", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.4)
    monkeypatch.setattr(config, "VDA_BROKER_HOST", "127.0.0.1")
    monkeypatch.setattr(config, "VDA_BROKER_PORT", port)
    monkeypatch.setattr(config, "VDA_SERIAL_NUMBER", "TEST-1")
    monkeypatch.setattr(config, "VDA_STATE_PERIOD_S", 10.0)
    yield port
    p.terminate()
    p.wait()


class Fleet:
    """A tiny master control: publishes orders / instant actions, keeps the last state."""
    def __init__(self, port):
        self.base = f"{config.VDA_INTERFACE_NAME}/v2/{config.VDA_MANUFACTURER}/TEST-1"
        self.state = None
        self.conn = None
        self.factsheet = None
        try:
            self.c = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        except AttributeError:
            self.c = mqtt.Client()
        self.c.on_message = self._msg
        self.c.connect("127.0.0.1", port)
        self.c.subscribe(self.base + "/#")
        self.c.loop_start()
        self.hid = 0

    def _msg(self, c, u, m):
        try:
            d = json.loads(m.payload)
        except ValueError:
            return                                   # our own bad test message echoed back
        if m.topic.endswith("/state"):
            self.state = d
        elif m.topic.endswith("/connection"):
            self.conn = d
        elif m.topic.endswith("/factsheet"):
            self.factsheet = d

    def send(self, topic, body):
        self.hid += 1
        hdr = {"headerId": self.hid, "timestamp": "2026-12-17T00:00:00.000Z", "version": "2.0.0",
               "manufacturer": config.VDA_MANUFACTURER, "serialNumber": "TEST-1"}
        self.c.publish(f"{self.base}/{topic}", json.dumps({**hdr, **body}))

    def order(self, oid, upd, tags):
        nodes = [{"nodeId": t, "sequenceId": 2 * i, "released": True, "actions": []} for i, t in enumerate(tags)]
        edges = [{"edgeId": f"{a}-{b}", "sequenceId": 2 * i + 1, "released": True, "startNodeId": a,
                  "endNodeId": b, "actions": []} for i, (a, b) in enumerate(zip(tags, tags[1:]))]
        self.send("order", {"orderId": oid, "orderUpdateId": upd, "nodes": nodes, "edges": edges})

    def instant(self, aid, atype):
        self.send("instantActions", {"actions": [{"actionId": aid, "actionType": atype, "blockingType": "NONE",
                                                  "actionParameters": []}]})

    def stop(self):
        self.c.loop_stop()
        self.c.disconnect()


async def until(cond, timeout=3.0):
    t = time.monotonic() + timeout
    while time.monotonic() < t:
        if cond():
            return True
        await asyncio.sleep(0.05)
    raise AssertionError("condition not met in time")


def tag(st, t):
    st.latest_rfid_tag = t
    st.rfid_tag_count += 1


def test_order_pause_cancel_and_finish(broker, monkeypatch):
    monkeypatch.setattr(config, "VDA_START_ON_ORDER", True)     # option: the order presses START itself
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "armed"
        agv = vda.Vda5050Agv(st)
        task = asyncio.create_task(agv.run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        await until(lambda: fleet.factsheet is not None)
        assert fleet.factsheet["typeSpecification"]["navigationTypes"] == ["PHYSICAL_LINE_GUIDED"]

        # order: homepost -> slow tag -> line 1 C-tag -> homepost
        fleet.order("o1", 0, ["0000", "0014", "00C1", "0000"])
        await until(lambda: st.kb_start_request)
        assert st.selected_fork_target == "point_1"              # 00C1 requires_target point_1
        st.kb_start_request = False
        st.current_mode = "running"                              # mode_manager would do this
        await until(lambda: fleet.state and fleet.state["orderId"] == "o1" and fleet.state["driving"])
        assert [n["nodeId"] for n in fleet.state["nodeStates"]] == ["0014", "00C1", "0000"]
        assert fleet.state["lastNodeId"] == "0000" and fleet.state["operatingMode"] == "AUTOMATIC"

        tag(st, "0014")                                          # AGV reads the slow tag
        await until(lambda: [n["nodeId"] for n in fleet.state["nodeStates"]] == ["00C1", "0000"])
        assert fleet.state["lastNodeId"] == "0014" and fleet.state["lastNodeSequenceId"] == 2
        assert [e["edgeId"] for e in fleet.state["edgeStates"]] == ["0014-00C1", "00C1-0000"]

        # a second order while o1 runs is refused
        fleet.order("o2", 0, ["0000", "00C2"])
        await until(lambda: any(e["errorType"] == "orderUpdateError" for e in fleet.state["errors"]))
        assert st.selected_fork_target == "point_1"

        # pause / resume
        fleet.instant("p1", "startPause")
        await until(lambda: st.vda_pause and fleet.state["paused"] and not fleet.state["driving"])
        fleet.instant("p2", "stopPause")
        await until(lambda: not st.vda_pause and fleet.state["driving"])

        # cancel: AUTO must end (mode_manager acts on vda_cancel_request)
        fleet.instant("c1", "cancelOrder")
        await until(lambda: st.vda_cancel_request)
        st.vda_cancel_request = False
        st.last_run_end = "cancel"
        st.current_mode = "armed"
        await until(lambda: any(a["actionId"] == "c1" and a["actionStatus"] == "FINISHED"
                                for a in fleet.state["actionStates"]))
        assert fleet.state["nodeStates"] == [] and fleet.state["driving"] is False

        # cancel again: nothing to cancel
        fleet.instant("c2", "cancelOrder")
        await until(lambda: any(e["errorType"] == "noOrderToCancel" for e in fleet.state["errors"]))

        # a new order runs to the homepost and finishes
        fleet.order("o3", 0, ["0000", "00C2", "0000"])
        await until(lambda: st.kb_start_request and st.selected_fork_target == "point_2")
        st.kb_start_request = False
        st.current_mode = "running"
        await until(lambda: fleet.state["orderId"] == "o3" and fleet.state["errors"] == [])
        tag(st, "00C2")
        tag(st, "0000")
        st.last_run_end = "homepost"
        st.current_mode = "armed"
        await until(lambda: fleet.state["nodeStates"] == [] and fleet.state["lastNodeId"] == "0000"
                    and not fleet.state["driving"])
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()


def test_orders_refused_in_manual_and_emergency(broker):
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "manual"
        task = asyncio.create_task(vda.Vda5050Agv(st).run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        fleet.order("m1", 0, ["0000", "00C1"])
        await until(lambda: fleet.state and any(e["errorType"] == "orderError" for e in fleet.state["errors"]))
        assert not st.kb_start_request and fleet.state["operatingMode"] == "MANUAL"
        st.current_mode = "emergency"
        st.emergency_active = True
        await until(lambda: fleet.state["safetyState"]["eStop"] == "MANUAL"
                    and any(e["errorType"] == "emergencyStop" for e in fleet.state["errors"]))
        fleet.instant("x", "startPause")             # pause works, but nothing can clear the emergency
        await until(lambda: fleet.state["paused"])
        assert st.emergency_active
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()


def test_bad_messages_give_errors(broker):
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "armed"
        task = asyncio.create_task(vda.Vda5050Agv(st).run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        fleet.c.publish(fleet.base + "/order", "{not json")
        await until(lambda: fleet.state and any(e["errorType"] == "validationError" for e in fleet.state["errors"]))
        fleet.instant("u1", "pick")
        await until(lambda: any(a["actionId"] == "u1" and a["actionStatus"] == "FAILED"
                                for a in fleet.state["actionStates"]))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()


def test_last_will_on_crash(broker):
    """Broker must tell the fleet CONNECTIONBROKEN when the AGV vanishes."""
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "armed"
        agv = vda.Vda5050Agv(st)
        task = asyncio.create_task(agv.run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        agv.client._sock.close() if getattr(agv.client, "_sock", None) else None   # simulate network loss
        agv.client.loop_stop()
        await until(lambda: fleet.conn["connectionState"] == "CONNECTIONBROKEN", timeout=60)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()


def test_default_order_waits_for_start_button(broker, monkeypatch):
    """START_ON_ORDER false (AGV1): the order selects the line, START stays on the AGV."""
    monkeypatch.setattr(config, "VDA_START_ON_ORDER", False)
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "armed"
        task = asyncio.create_task(vda.Vda5050Agv(st).run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        fleet.order("w1", 0, ["0000", "00AA", "00C1", "0000"])
        await until(lambda: fleet.state and fleet.state["orderId"] == "w1")
        assert st.selected_fork_target == "point_1" and not st.kb_start_request
        assert any(i["infoType"] == "waitingForStart" for i in fleet.state["informations"])
        assert st.vda_status["waiting_start"] and fleet.state["driving"] is False
        await asyncio.sleep(4)                                  # no timeout: it just waits
        assert fleet.state["nodeStates"] and fleet.state["errors"] == []
        st.current_mode = "running"                             # operator presses START on the AGV
        await until(lambda: fleet.state["driving"]
                    and not any(i["infoType"] == "waitingForStart" for i in fleet.state["informations"]))
        assert not st.vda_status["waiting_start"]
        tag(st, "00AA")
        await until(lambda: [n["nodeId"] for n in fleet.state["nodeStates"]] == ["00C1", "0000"])
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()
