#!/usr/bin/env python3
"""Desk test of the sidecar without the AGV: plays the KIM2A controller.

Sends wheel odometry for a drive around the fake hall (lrm020 mode:=fake) and
prints the map pose the sidecar sends back. Run the sidecar first:

    ros2 launch kim2a_loc mapping.launch.py lidar_mode:=fake          # survey the fake hall
    python3 localization/tools/fake_controller.py --laps 2
    ros2 run nav2_map_server map_saver_cli -f /tmp/fakehall
    ros2 launch kim2a_loc localization.launch.py map:=/tmp/fakehall.yaml lidar_mode:=fake
    python3 localization/tools/fake_controller.py --at-home --laps 1

The route: from the start (3, 6) 20 m east, a U-turn (radius 2 m), 20 m back,
a U-turn back to the start. 0.5 m/s straights, 0.3 m/s turns.
"""

import argparse
import math
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from core import loc_link  # noqa: E402

R_WHEEL, TRACK = 0.09, 0.46


def segments(laps):
    for _ in range(laps):
        yield ("straight", 20.0, 0.5)
        yield ("turn", math.pi, 0.3)
        yield ("straight", 20.0, 0.5)
        yield ("turn", math.pi, 0.3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--laps", type=int, default=1)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--odom-port", type=int, default=47801)
    ap.add_argument("--pose-port", type=int, default=47802)
    ap.add_argument("--at-home", action="store_true", help="send at_home first (seed AMCL at the homepost)")
    ap.add_argument("--hz", type=float, default=50.0)
    a = ap.parse_args()

    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", a.pose_port))
    rx.setblocking(False)
    dest = (a.host, a.odom_port)
    dt = 1.0 / a.hz
    left = right = 0.0
    seq = 0

    def send(vl, vr):
        nonlocal left, right, seq
        left += vl * dt
        right += vr * dt
        seq += 1
        tx.sendto(loc_link.odom(seq, time.time(), left, right, vl, vr, True, "running",
                                0.5 * (vl + vr) * R_WHEEL), dest)

    def drain(tag=""):
        last = None
        while True:
            try:
                last = loc_link.decode(rx.recvfrom(2048)[0])
            except BlockingIOError:
                break
        if last:
            print(f"{tag:10s} {last['state']:8s} x {last['x']:7.3f} y {last['y']:7.3f} "
                  f"yaw {math.degrees(last['yaw']):7.1f}  σ {last['sx'] * 1000:4.0f}/{last['sy'] * 1000:4.0f} mm  {last['detail']}")

    for _ in range(int(3 * a.hz)):          # stand still: the IMU bias window
        send(0.0, 0.0)
        time.sleep(dt)
    if a.at_home:
        tx.sendto(loc_link.command("at_home"), dest)
    for kind, amount, v in segments(a.laps):
        if kind == "straight":
            w = v / R_WHEEL
            for i in range(int(amount / v * a.hz)):
                send(w, w)
                time.sleep(dt)
                if i % int(a.hz) == 0:
                    drain("straight")
        else:
            omega = v / 2.0                  # radius 2 m
            vl = (v - omega * TRACK / 2) / R_WHEEL
            vr = (v + omega * TRACK / 2) / R_WHEEL
            for i in range(int(amount / omega * a.hz)):
                send(vl, vr)
                time.sleep(dt)
                if i % int(a.hz) == 0:
                    drain("turn")
    for _ in range(int(a.hz)):
        send(0.0, 0.0)
        time.sleep(dt)
    drain("end")


if __name__ == "__main__":
    main()
