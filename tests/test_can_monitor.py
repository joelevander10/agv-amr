import asyncio
import os
import time

import pytest

from core.can_monitor import CanMonitor, StopDetector, id_name, save_snapshot


def test_id_names():
    assert id_name(0x186) == "MGS1600 TPDO1"
    assert id_name(0x000) == "NMT"
    assert id_name(0x181) == "TPDO1 node 1"
    assert id_name(0x701) == "heartbeat node 1"


def test_counts_gaps_and_errors():
    m = CanMonitor(gap_s=0.5)
    m.link_up(0.0, "slcan0")
    m.on_tx(0.0, 0x000, b"\x01\x06", True, "NMT")
    for i in range(10):
        m.on_rx(0.1 + i * 0.01, 0x186, b"\x00\x00\x00\x00\x02")
    m.on_rx(1.5, 0x186, b"\x00\x00\x00\x00\x02")                 # 1.31 s gap
    m.on_rx(1.51, 0x186, b"", error_frame=True)
    m.bad_frame(1.52, 0x186, b"\x01", "too short")
    m.on_tx(1.6, 0x000, b"\x01\x06", False)
    m.link_down(2.0, "unplugged")
    e = m.errors
    assert (e["gaps"], e["error_frames"], e["bad_frames"], e["send_failed"], e["link_lost"]) == (1, 1, 1, 1, 1)
    rows = {(r["dir"], r["id"]): r for r in m.id_table(1.6)}
    assert rows[("RX", "186")]["n"] == 11 and rows[("RX", "186")]["max_gap_s"] == pytest.approx(1.31, abs=0.01)
    assert rows[("TX", "000")]["n"] == 2


def test_silence_reported_once():
    m = CanMonitor(gap_s=0.5)
    m.link_up(0.0, "x")
    m.on_rx(0.0, 0x186, b"\x00" * 5)
    assert not m.check_silence(0.3)
    assert m.check_silence(0.7)
    assert not m.check_silence(0.9)              # once per silence
    m.on_rx(1.0, 0x186, b"\x00" * 5)
    assert m.check_silence(1.6)


def test_snapshot_file(tmp_path):
    m = CanMonitor(buffer_s=10)
    now = time.monotonic()
    m.link_up(now - 5, "slcan0")
    m.on_rx(now - 20, 0x186, b"\xAA" * 5)        # older than the buffer: not listed
    m.on_rx(now - 1, 0x186, b"\x01\x00\x02\x00\x02")
    name = save_snapshot(m, str(tmp_path), "left RUNNING (armed)", "mode armed")
    text = open(os.path.join(tmp_path, name)).read()
    assert name.startswith("can_") and name.endswith("left_running__armed.txt")
    assert "01 00 02 00 02" in text and "AA AA AA AA AA" not in text.split("# events:")[1]
    assert "# AGV: mode armed" in text


def test_keep_prunes(tmp_path):
    m = CanMonitor()
    for i in range(5):
        open(os.path.join(tmp_path, f"can_2026010{i}_000000_x.txt"), "w").close()
    save_snapshot(m, str(tmp_path), "manual", keep=3)
    assert len(os.listdir(tmp_path)) == 3


def test_stop_detector():
    d = StopDetector()
    assert d.update("running", False, False, True, False, False) == []
    assert d.update("running", False, False, False, False, False) == ["tape lost while RUNNING"]
    assert d.update("armed", False, False, False, False, False) == ["left RUNNING (armed)"]
    assert d.update("emergency", True, False, True, False, False) == ["EMERGENCY"]
    assert d.update("emergency", True, True, True, False, True) == ["SYSTEM ERROR", "CAN bus silent"]


def test_can_watch_saves_after_post_window(tmp_path, monkeypatch):
    import config
    from drivers.can_watch import can_watch
    from state import AMRState
    monkeypatch.setattr(config, "CAN_MON_POST_S", 0.2)
    monkeypatch.setattr(config, "CAN_MON_FOLDER", str(tmp_path))

    async def scenario():
        st = AMRState()
        st.can_monitor = CanMonitor(gap_s=5.0)
        st.can_monitor.link_up(time.monotonic(), "slcan0")
        st.current_mode = "running"
        st.latest_sensor = {"tape_detected": True, "sensor_failure": False}
        task = asyncio.create_task(can_watch(st))
        await asyncio.sleep(0.15)
        st.current_mode = "armed"                       # the AGV stops
        await asyncio.sleep(0.1)
        assert os.listdir(tmp_path) == []               # still inside POST_S
        await asyncio.sleep(0.3)
        task.cancel()
        return st
    st = asyncio.run(scenario())
    files = os.listdir(tmp_path)
    assert len(files) == 1 and "left_running" in files[0] and st.can_snapshots_last == files[0]
