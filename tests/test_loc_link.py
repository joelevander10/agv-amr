import filecmp
import math
import os

import pytest

from core import loc_link
from conftest import ROOT


def test_odom_roundtrip():
    m = loc_link.decode(loc_link.odom(7, 12.5, 1.0, -2.0, 0.1, 0.2, True, "running", 0.4))
    assert m["t"] == "odom" and m["spd"] == 0.4 and m["seq"] == 7 and m["l"] == 1.0 and m["r"] == -2.0 and m["ok"] is True


def test_pose_roundtrip_and_state_check():
    m = loc_link.decode(loc_link.pose(1.0, 2.0, 3.0, 0.5, 0.01, 0.02, 0.03, "READY", "kim2a rev 1"))
    assert m["state"] == "READY" and m["map"] == "kim2a rev 1" and m["yaw"] == 0.5
    with pytest.raises(loc_link.LinkError):
        loc_link.pose(1, 2, 3, 0, 0, 0, 0, "MAYBE")


@pytest.mark.parametrize("data", [b"", b"nope", b"[1]", b'{"v":2,"t":"odom"}', b'{"v":1,"t":"x"}',
                                  b'{"v":1,"t":"odom","stamp":"NaN","l":0,"r":0,"vl":0,"vr":0,"spd":0}',
                                  b'{"v":1,"t":"cmd","name":"drive"}'])
def test_bad_datagrams_rejected(data):
    with pytest.raises(loc_link.LinkError):
        loc_link.decode(data)


def test_commands():
    assert loc_link.decode(loc_link.command("at_home"))["name"] == "at_home"
    with pytest.raises(loc_link.LinkError):
        loc_link.command("go")


def test_sidecar_copy_is_identical():
    a = os.path.join(ROOT, "core", "loc_link.py")
    b = os.path.join(ROOT, "localization", "ros2_ws", "src", "kim2a_loc", "kim2a_loc", "loc_link.py")
    assert filecmp.cmp(a, b, shallow=False), "copy core/loc_link.py to the sidecar package"
