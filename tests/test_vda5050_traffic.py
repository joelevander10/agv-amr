"""VDA 5050 traffic control: the AGV drives only up to its last RELEASED node.

Merge example (README 11b): 0000 homepost -> 00AB request -> 01E1 wait tag |
00F1 exit -> 0000. Released up to 01E1, 00F1 and 0000 on the horizon.
"""
import asyncio
import time

import pytest

import config
import modes
import rfid_processor
from core import vda5050 as vda
from state import AMRState

ROUTE = ["0000", "00AB", "01E1", "00F1", "0000"]


def order(oid, upd, tags, released, first_seq=0):
    nodes = [{"nodeId": t, "sequenceId": first_seq + 2 * i, "released": i < released, "actions": []}
             for i, t in enumerate(tags)]
    edges = [{"edgeId": f"{a}-{b}", "sequenceId": first_seq + 2 * i + 1, "released": i + 1 < released,
              "startNodeId": a, "endNodeId": b, "actions": []} for i, (a, b) in enumerate(zip(tags, tags[1:]))]
    return {"orderId": oid, "orderUpdateId": upd, "nodes": nodes, "edges": edges}


def read(st, agv, t):
    """What rfid_processor does with a tag, then one loop of the VDA task."""
    st.latest_rfid_tag = t
    rfid_processor._vda_hold_check(st, t)
    st.rfid_tag_count += 1
    agv._follow_agv()
    agv._traffic()


@pytest.fixture
def agv():
    st = AMRState()
    st.current_mode = "armed"
    a = vda.Vda5050Agv(st)
    a.on_order(order("t1", 0, ROUTE, released=3))          # 0000 00AB 01E1 released
    assert a.order_active
    st.current_mode = "running"                              # START on the AGV
    a._follow_agv()
    a._traffic()
    return st, a


def test_stops_at_last_released_node_and_drives_on_after_update(agv):
    st, a = agv
    assert st.vda_stop_tags == {"01E1"} and st.vda_horizon_tags == {"00F1"}   # 0000 = here, not counted
    read(st, a, "0000")                                      # homepost read again at the start: nothing
    assert st.vda_wait_release is None and a.last_node_id == "0000"
    read(st, a, "00AB")
    assert st.vda_wait_release is None and a.state_body()["driving"]
    read(st, a, "01E1")                                      # last released node: stop here
    w = st.vda_wait_release
    assert w == {"node": "01E1", "next": "00F1", "overrun": False}
    body = a.state_body()
    assert body["driving"] is False and body["newBaseRequest"] is True
    assert any(i["infoType"] == "waitingForRelease" for i in body["informations"])
    read(st, a, "01E1")                                      # second tag of the double tag: still waiting
    assert st.vda_wait_release["overrun"] is False

    # fleet manager: zone free -> order update from the stitching node 01E1
    a.on_order(order("t1", 1, ["01E1", "00F1", "0000"], released=3, first_seq=4))
    assert st.vda_wait_release is None and a.state_body()["driving"]
    assert [n["nodeId"] for n in a.nodes] == ["00F1", "0000"] and all(n["released"] for n in a.nodes)
    assert st.vda_stop_tags == set() and st.vda_horizon_tags == set()
    read(st, a, "00F1")
    assert st.vda_wait_release is None and a.errors == []


def test_update_must_start_at_last_released_node(agv):
    st, a = agv
    a.on_order(order("t1", 1, ["00F1", "0000"], released=2, first_seq=6))
    assert a.errors[-1]["errorType"] == "orderUpdateError" and a.order_update_id == 0
    assert st.vda_stop_tags == {"01E1"}                      # unchanged


def test_released_before_arrival_no_stop(agv):
    st, a = agv
    read(st, a, "00AB")
    a.on_order(order("t1", 1, ["01E1", "00F1", "0000"], released=3, first_seq=4))   # zone was free
    assert [n["nodeId"] for n in a.nodes] == ["01E1", "00F1", "0000"]
    read(st, a, "01E1")
    assert st.vda_wait_release is None and a.state_body()["driving"]
    assert a.target is None and st.selected_fork_target is None   # 01E1 = "main": fork tag 00AB does not pick line 2


def test_missed_wait_tag_hard_stop(agv):
    st, a = agv
    read(st, a, "00AB")
    read(st, a, "00F1")                                      # both 01E1 tags missed: 00F1 not released
    w = st.vda_wait_release
    assert w and w["overrun"] is True and w["node"] == "00F1"
    assert any(e["errorType"] == "nodeNotReleased" for e in a.errors)
    a._traffic()
    assert st.vda_wait_release["overrun"] is True            # stays stopped
    a.on_order(order("t1", 1, ["01E1", "00F1", "0000"], released=3, first_seq=4))
    assert st.vda_wait_release is None and [n["nodeId"] for n in a.nodes] == ["0000"]


def test_wait_ends_with_auto_and_survives_broker_loss(agv):
    st, a = agv
    read(st, a, "00AB")
    read(st, a, "01E1")
    a.connected = False                                      # broker lost: keeps waiting
    a._traffic()
    assert st.vda_wait_release
    st.current_mode = "armed"                                # RESET on the AGV ends AUTO
    st.last_run_end = "reset"
    a._follow_agv()
    a._traffic()
    assert st.vda_wait_release is None and not a.order_active
    assert st.vda_stop_tags == set() and st.vda_horizon_tags == set()


def test_line_from_wait_tags_not_from_passed_fork_tags():
    st = AMRState()
    st.current_mode = "armed"
    a = vda.Vda5050Agv(st)
    # branch 3 trip passes main-line merge 1 (01E1) and fork 2 (00AB) first
    a.on_order(order("L3", 0, ["0000", "01E1", "00AB", "00AC", "00E3", "00F3", "0000"], released=3))
    assert a.target == "point_3" and st.selected_fork_target == "point_3"
    # an update keeps the line
    a.on_order(order("L3", 1, ["00AB", "00AC", "00E3", "00F3", "0000"], released=5, first_seq=4))
    assert a.order_update_id == 1 and st.selected_fork_target == "point_3"
    # no wait tags at all: the old rule (first fork / C-tag) still works
    b = vda.Vda5050Agv(AMRState())
    b.state.current_mode = "armed"
    b.on_order(order("o", 0, ["0000", "0014", "00C1", "0000"], released=4))
    assert b.target == "point_1"


def test_order_without_horizon_never_waits():
    st = AMRState()
    st.current_mode = "armed"
    a = vda.Vda5050Agv(st)
    a.on_order(order("t2", 0, ROUTE, released=5))
    st.current_mode = "running"
    for t in ROUTE[1:]:
        read(st, a, t)
        assert st.vda_wait_release is None
    assert st.vda_stop_tags == set() and st.vda_horizon_tags == set()


def test_hold_check_only_while_running():
    st = AMRState()
    st.vda_stop_tags = frozenset({"01E1"})
    st.current_mode = "armed"
    rfid_processor._vda_hold_check(st, "01e1")
    assert st.vda_wait_release is None
    st.current_mode = "running"
    rfid_processor._vda_hold_check(st, "01e1")
    assert st.vda_wait_release["node"] == "01E1"


# ── AUTO mode: soft stop, hold with the brakes on, drive on ──────────────────
class _Rec:
    def start(self): pass
    def stop(self): pass
    def record(self, **k): pass


def test_auto_mode_soft_stop_hold_and_resume(monkeypatch):
    monkeypatch.setattr(modes, "RunRecorder", _Rec)
    monkeypatch.setattr(config, "accel_rate", lambda m: 1.0)      # reach SLOW quickly in the test
    brakes = []
    real_brake = modes.motion.set_brake

    async def brake(state):
        brakes.append(time.monotonic())
        await real_brake(state)
    monkeypatch.setattr(modes.motion, "set_brake", brake)

    async def go():
        st = AMRState()
        st.current_mode = "running"
        st.speed_mode = "SLOW"
        st.can_last_rx = time.time()
        stop = False

        async def feed():
            while not stop:
                st.can_last_rx = time.time()
                await st.sensor_queue.put({"left_mm": 0, "right_mm": 0, "tape_detected": True,
                                           "left_marker": False, "right_marker": False,
                                           "sensor_failure": False})
                await asyncio.sleep(0.01)
        f = asyncio.create_task(feed())
        task = asyncio.create_task(modes.auto_mode(st))
        slow = config.AUTO_TARGET_SLOW_SPEED
        t0 = time.monotonic()
        while st.target_speed < slow - 1e-6:
            assert time.monotonic() - t0 < 3
            await asyncio.sleep(0.01)

        # wait tag read: slows down with DECEL_RATE (not at once), then brakes and holds
        st.vda_wait_release = {"node": "01E1", "next": "00F1", "overrun": False}
        t1 = time.monotonic()
        await asyncio.sleep(0.05)
        assert 0 < st.target_speed < slow and not brakes                # ramping down
        while not brakes:
            assert time.monotonic() - t1 < slow / config.DECEL_RATE + 1.0
            await asyncio.sleep(0.01)
        t_stop = brakes[0] - t1
        assert t_stop >= 0.7 * slow / config.DECEL_RATE
        await asyncio.sleep(0.3)
        assert st.target_speed == 0.0 and len(brakes) == 1            # holds, brakes on

        # released: drives on by itself
        st.vda_wait_release = None
        t2 = time.monotonic()
        while st.target_speed < slow - 1e-6:
            assert time.monotonic() - t2 < 3
            await asyncio.sleep(0.01)

        # overrun: hard stop at once
        n = len(brakes)
        st.vda_wait_release = {"node": "00F1", "next": "0000", "overrun": True}
        await asyncio.sleep(0.05)
        assert len(brakes) == n + 1 and st.target_speed == 0.0
        stop = True
        task.cancel()
        f.cancel()
        await asyncio.gather(task, f, return_exceptions=True)
    asyncio.run(go())


# ── over MQTT, like a real fleet manager ─────────────────────────────────────
def test_wait_and_release_over_mqtt(broker):
    from tests.test_vda5050 import Fleet, until
    fleet = Fleet(broker)

    async def go():
        st = AMRState()
        st.current_mode = "armed"
        task = asyncio.create_task(vda.Vda5050Agv(st).run())
        await until(lambda: fleet.conn and fleet.conn["connectionState"] == "ONLINE")
        fleet.send("order", order("m1", 0, ROUTE, released=3))
        await until(lambda: fleet.state and fleet.state["orderId"] == "m1")
        st.current_mode = "running"
        for t in ("00AB", "01E1"):
            st.latest_rfid_tag = t
            rfid_processor._vda_hold_check(st, t)
            st.rfid_tag_count += 1
            await asyncio.sleep(0.15)
        await until(lambda: fleet.state["lastNodeId"] == "01E1" and fleet.state["newBaseRequest"]
                    and not fleet.state["driving"])
        assert st.vda_status["wait_release"]["node"] == "01E1"
        fleet.send("order", order("m1", 1, ["01E1", "00F1", "0000"], released=3, first_seq=4))
        await until(lambda: fleet.state["orderUpdateId"] == 1 and fleet.state["driving"]
                    and not fleet.state["newBaseRequest"])
        assert st.vda_wait_release is None
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(go())
    finally:
        fleet.stop()


from tests.test_vda5050 import broker  # noqa: E402,F401  (fixture)
