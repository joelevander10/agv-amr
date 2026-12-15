from conftest import engineer
import asyncio
import csv
import os
import time

import pytest

import app.app as web
from core.rfid_monitor import RfidMonitor, append_passes_csv, parse_read, profile_tags, save_snapshot
from drivers.rfid_tcp import _crc16, parse_frames, tag_from_frame
from state import AMRState


def tag_frame(tag="00AC", rssi=-62, ant=1, ch=5):
    """rssi in dBm (sent as 0.1 dBm, like the reader)."""
    epc = bytes.fromhex("E200" + tag + "0000000000000001")             # 12-byte EPC, tag = bytes 2-3
    data = bytes([0x00]) + int(round(rssi * 10)).to_bytes(2, "big", signed=True) + bytes([ant, ch, len(epc)]) + epc
    body = bytes([0xCF, 0xFF, 0x00, 0x01, len(data)]) + data
    c = _crc16(body)
    return body + bytes([c >> 8, c & 0xFF])


def test_parse_read_matches_driver():
    f = tag_frame("00AC", -62, 1, 5)
    assert parse_frames(bytearray(f)) == [f]                            # valid CRC
    assert tag_from_frame(f) == "00AC"
    tag, epc, rssi, ant, ch = parse_read(f)
    assert (tag, rssi, ant, ch) == ("00AC", -62, 1, 5) and epc.startswith("E20000AC")
    assert parse_read(bytes.fromhex("CFFF0070002415")) is None


def test_passes_weak_and_stats():
    m = RfidMonitor(pass_gap_s=1.0, weak_reads=1, known_tags={"00AC"})
    m.link_up(0.0, "192.168.5.10:2022")
    ctx = {"mode": "running", "speed": "MEDIUM", "v": 0.5, "branch": "point_3"}
    for i in range(5):                                                  # good pass: 5 reads
        m.on_frame(1.0 + i * 0.05, tag_frame("00AC", -60 + i), ctx, wall=1000.0)
    m.tick(2.0)
    assert m.take_finished() == []                                      # still under the reader (0.8 s)
    m.tick(2.5)
    assert [p["tag"] for p in m.take_finished()] == ["00AC"]
    m.on_frame(3.0, tag_frame("00DC", -70), ctx, wall=1002.0)           # weak pass: 1 read
    m.tick(4.5)
    done = m.take_finished()
    assert done[0]["tag"] == "00DC" and done[0]["weak"] and done[0]["known"] is False
    m.on_frame(10.0, tag_frame("00AC", -58), ctx, wall=1010.0)          # second pass of 00AC
    m.on_frame(10.1, tag_frame("00AC", -58), ctx, wall=1010.0)
    m.tick(12.0)
    rows = {r["tag"]: r for r in m.tag_table()}
    assert rows["00AC"]["passes"] == 2 and rows["00AC"]["min_reads"] == 2 and rows["00AC"]["rssi_best"] == -56.0
    assert rows["00DC"]["weak"] == 1
    assert m.counts["weak_passes"] == 1 and m.counts["reads"] == 8
    p = m.recent_passes()[0]
    assert p["reads"] == 5 and p["speed"] == "MEDIUM" and p["branch"] == "point_3" and p["dur_s"] == pytest.approx(0.2)


def test_connect_failures_logged_once_a_minute():
    m = RfidMonitor()
    m.address = "192.168.5.10:2022"
    for t in range(0, 30, 2):
        m.link_down(float(t), "timed out")
    assert len(m.events) == 1 and m.counts["link_lost"] == 0
    m.link_up(40.0, "x")
    m.link_down(41.0, "reset")
    assert m.counts["link_lost"] == 1


def test_csv_and_snapshot(tmp_path):
    m = RfidMonitor()
    m.on_frame(time.monotonic(), tag_frame("00AC"), {"mode": "running", "speed": "SLOW", "v": 0.09, "branch": None})
    m.tick(time.monotonic() + 2)
    append_passes_csv(str(tmp_path), m.take_finished())
    files = os.listdir(tmp_path)
    assert len(files) == 1 and files[0].startswith("passes_")
    rows = list(csv.DictReader(open(tmp_path / files[0])))
    assert rows[0]["tag"] == "00AC" and rows[0]["dec"] == "172" and rows[0]["weak"] == "1"
    name = save_snapshot(m, str(tmp_path), "weak pass 00AC", "mode running")
    text = open(tmp_path / name).read()
    assert "00AC" in text and "WEAK" in text


def test_profile_tags():
    assert profile_tags([{"trigger": {"type": "rfid", "rfid_tag": "00ac"}},
                         {"trigger": {"type": "marker"}}]) == {"00AC"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "RFID_MON_FOLDER", str(tmp_path))
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    st = AMRState()
    st.rfid_monitor = RfidMonitor()
    st.rfid_monitor.link_up(time.monotonic(), "192.168.5.10:2022")
    st.rfid_monitor.on_frame(time.monotonic(), tag_frame("00AC"), {})
    st.rfid_monitor.tick(time.monotonic() + 2)
    append_passes_csv(str(tmp_path), st.rfid_monitor.take_finished())
    monkeypatch.setattr(web, "_state", st)
    web.app.testing = True
    yield engineer(web.app.test_client())
    loop.close()


def test_page_api_files(client):
    assert client.get("/rfid").status_code == 200
    d = client.get("/api/rfid").get_json()
    assert d["enabled"] and d["connected"] and d["last_tag"] == "00AC" and d["passes"][0]["tag"] == "00AC"
    assert d["days"] and d["reads"][0]["tag"] == "00AC"
    name = client.post("/api/rfid/snapshot").get_json()["name"]
    assert client.get("/api/rfid").get_json()["snapshots"][0]["name"] == name
    assert b"00AC" in client.get(f"/api/rfid/file/{name}").data
    assert client.get(f"/api/rfid/file/{d['days'][0]['name']}").status_code == 200
    assert client.get("/api/rfid/file/..%2Fconfig.py").status_code in (400, 404)
    assert client.post("/api/rfid/clear").get_json()["ok"]
    assert client.get("/api/rfid").get_json()["counts"]["passes"] == 0


def test_continuous_inventory_started_and_restarted(monkeypatch):
    """The AGV starts a continuous inventory after connecting and starts it
    again when the reader ends it (status 0x12) — the reader then reads all
    the time even if it is saved in Answer mode."""
    import config
    from drivers.rfid_tcp import INVENTORY_START, RFIDReader, build_frame

    assert INVENTORY_START.hex().upper() == "CFFF0001050000000000F5B5"
    assert build_frame(0x0070).hex().upper() == "CFFF0070002415"            # same CRC as the init command

    starts = []

    async def fake_reader(reader, writer):
        await reader.readexactly(7)                                       # device-info init
        for round_ in range(2):
            starts.append(await reader.readexactly(len(INVENTORY_START)))
            for _ in range(3):                                            # reads only while inventorying
                writer.write(tag_frame("0014"))
                await writer.drain()
                await asyncio.sleep(0.02)
            done = bytes([0xCF, 0x00, 0x00, 0x01, 0x01, 0x12])          # inventory finished
            c = _crc16(done)
            writer.write(done + bytes([c >> 8, c & 0xFF]))
            await writer.drain()
        await asyncio.sleep(0.5)
        writer.close()

    async def go():
        srv = await asyncio.start_server(fake_reader, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        monkeypatch.setattr(config, "RFID_IP", "127.0.0.1")
        monkeypatch.setattr(config, "RFID_PORT", port)
        monkeypatch.setattr(config, "RFID_INVENTORY", "continuous")
        st = AMRState()
        st.rfid_monitor = RfidMonitor()
        task = asyncio.create_task(RFIDReader().run(st))
        await asyncio.sleep(0.8)
        task.cancel()
        srv.close()
        return st

    loop = asyncio.new_event_loop()
    try:
        st = loop.run_until_complete(go())
    finally:
        loop.close()
    assert starts == [INVENTORY_START, INVENTORY_START]                 # started, then restarted
    assert st.rfid_queue.qsize() == 6
    texts = [e[1] for e in st.rfid_monitor.events]
    assert "continuous inventory started (connected)" in texts
    assert "continuous inventory started (ended by the reader)" in texts
