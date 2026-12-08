import math

import pytest

from kim2a_loc import home_pose, lrm020
from kim2a_loc.diff_odom import DiffOdom, body_speed
from kim2a_loc.health import Health, Limits
from kim2a_loc.wit_imu import GYRO, WitParser


def test_body_speed():
    b = body_speed(10.0, 10.0, 0.09, 0.46)
    assert b.v == pytest.approx(0.9) and b.w == pytest.approx(0.0)
    assert body_speed(-1.0, 1.0, 0.09, 0.46).w == pytest.approx(2 * 0.09 / 0.46)


def test_diff_odom_square_quarter_turn():
    o = DiffOdom(0.1, 0.5)
    o.update(0.0, 0.0)
    for i in range(1, 11):                                 # 1 m straight in 10 cm steps
        x, y, yaw = o.update(i * 1.0, i * 1.0)
    assert (x, y, yaw) == pytest.approx((1.0, 0.0, 0.0))
    turn = (math.pi / 2) * 0.5 / 2 / 0.1                   # spin 90 deg left, in 20 steps
    for i in range(1, 21):
        x, y, yaw = o.update(10.0 - turn * i / 20, 10.0 + turn * i / 20)
    assert yaw == pytest.approx(math.pi / 2) and x == pytest.approx(1.0)
    o.update(1000.0, 1000.0)                               # a reset on the controller side
    assert o.resets == 1


def test_health_flow():
    h = Health(Limits(confirm_n=3, lost_s=1.0, silent_m=3.0))
    assert h.state == "NO_MAP"
    h.seeded("test")
    for t in range(3):
        h.amcl_update(float(t), 0.05, 0.05, 0.02)
    assert h.state == "READY"
    h.amcl_update(10.0, 0.5, 0.5, 0.02)
    assert h.state == "READY"                              # not yet lost_s
    h.amcl_update(11.2, 0.5, 0.5, 0.02)
    assert h.state == "LOST"
    h.seeded("home")
    for t in range(3):
        h.amcl_update(20.0 + t, 0.05, 0.05, 0.02)
    assert h.state == "READY"
    h.travelled(2.0)
    h.travelled(1.5)
    assert h.state == "LOST" and "no AMCL update" in h.detail


def test_mapping_health_never_ready():
    h = Health(mapping=True)
    h.seeded("x")
    h.amcl_update(0.0, 0.01, 0.01, 0.01)
    assert h.state == "MAPPING"


def test_lrm020_geometry_and_unknown_protocol():
    assert lrm020.BEAMS == 1081
    with pytest.raises(lrm020.ProtocolUnknown):
        lrm020.parse_frame(b"\x00" * 100)


def test_fake_room_ranges():
    room = lrm020.FakeRoom(length=30, width=12, noise=0.0)
    s = room.scan(3.0, 6.0, 0.0, beams=1081)
    mid = len(s.ranges) // 2                              # straight ahead: the 2 m block at x = 12
    assert s.ranges[mid] == pytest.approx(9.0, abs=0.01)
    left = s.ranges[-1]                                   # +135 deg
    assert math.isfinite(left)
    s2 = room.scan(3.0, 6.0, math.pi / 2, beams=1081)     # facing +y: wall at y=12
    assert s2.ranges[mid] == pytest.approx(6.0, abs=0.01)
    up = lrm020.flip_if_upside_down(s2, True)
    assert up.ranges[0] == s2.ranges[-1]


def test_home_pose_file(tmp_path):
    p = str(tmp_path / "home_poses.json")
    assert home_pose.get(p, "m") is None
    home_pose.save(p, "m", 1.0, 2.0, 0.5)
    assert home_pose.get(p, "m") == (1.0, 2.0, 0.5)


def test_wit_parser_gyro_frame():
    raw = bytes([0x55, GYRO]) + (0).to_bytes(2, "little", signed=True) * 2 + (1638).to_bytes(2, "little", signed=True) + b"\x00\x00"
    frame = raw + bytes([sum(raw) & 0xFF])
    f = WitParser().feed(frame, 1.0)[0]
    assert f.kind == GYRO and f.values[2] == pytest.approx(1638 * 2000 / 32768)
