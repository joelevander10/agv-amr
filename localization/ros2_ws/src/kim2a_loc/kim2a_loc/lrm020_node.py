"""lrm020_node: Wonsor LR-M020 -> /scan (sensor_msgs/LaserScan, frame `laser`).

    mode:=udp     read datagrams from the lidar (host/port) and decode them with
                  kim2a_loc.lrm020.parse_frame()  -> NOT WRITTEN YET (protocol unknown)
    mode:=tcp     same over a TCP stream
    mode:=capture save the raw datagrams to `capture_file` (to write the parser offline)
    mode:=fake    a synthetic hall (kim2a_loc.lrm020.FakeRoom), the AGV moving with
                  /odom_wheels: to test the whole sidecar on a desk

The lidar's obstacle FIELDS stay on the controller's digital inputs (DI12-15):
this node only provides the range data for the map.
"""

from __future__ import annotations

import math
import socket
import time

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import LaserScan

from kim2a_loc import lrm020


class Lrm020Node(Node):
    def __init__(self) -> None:
        super().__init__("lrm020")
        p = self.declare_parameter
        self.mode = p("mode", "fake").value
        self.host = p("host", "192.168.3.2").value
        self.port = int(p("port", 0).value)
        self.local_port = int(p("local_port", 0).value)
        self.frame_id = p("frame_id", "laser").value
        self.upside_down = bool(p("upside_down", False).value)
        self.capture_file = p("capture_file", "/tmp/lrm020_capture.bin").value
        self.pub = self.create_publisher(LaserScan, "/scan", 10)
        self.sock = None
        self._fake = None
        self._pose = [float(p("fake_start_x", 3.0).value), float(p("fake_start_y", 6.0).value),
                      float(p("fake_start_yaw", 0.0).value)]
        self._odom_last = None
        if self.mode == "fake":
            self._fake = lrm020.FakeRoom()
            self.create_subscription(Odometry, "/odom_wheels", self._on_odom, 20)
            self.create_timer(1.0 / lrm020.SCAN_HZ, self._fake_scan)
        elif self.mode in ("udp", "capture"):
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("0.0.0.0", self.local_port or self.port))
            self.sock.setblocking(False)
            self._cap = open(self.capture_file, "ab") if self.mode == "capture" else None
            self.create_timer(0.002, self._poll_udp)
        elif self.mode == "tcp":
            self.create_timer(0.002, self._poll_tcp)
        else:
            raise ValueError(f"mode must be fake, udp, tcp or capture, got {self.mode!r}")
        self.get_logger().info(f"LR-M020 mode {self.mode}")

    # ── real device ─────────────────────────────────────────────────────────
    def _handle(self, data: bytes) -> None:
        try:
            scan = lrm020.parse_frame(data)
        except lrm020.ProtocolUnknown as e:
            self.get_logger().error(str(e), throttle_duration_sec=10.0)
            return
        if scan is not None:
            self._publish(lrm020.flip_if_upside_down(scan, self.upside_down))

    def _poll_udp(self) -> None:
        for _ in range(100):
            try:
                data, _ = self.sock.recvfrom(65535)
            except BlockingIOError:
                return
            if self._cap is not None:
                self._cap.write(len(data).to_bytes(4, "little") + data)
                continue
            self._handle(data)

    def _poll_tcp(self) -> None:
        if self.sock is None:
            try:
                self.sock = socket.create_connection((self.host, self.port), timeout=1.0)
                self.sock.setblocking(False)
                self.get_logger().info(f"connected to {self.host}:{self.port}")
            except OSError as e:
                self.get_logger().error(f"LR-M020 {self.host}:{self.port}: {e}", throttle_duration_sec=5.0)
                self.sock = None
                return
        try:
            data = self.sock.recv(65535)
        except BlockingIOError:
            return
        except OSError as e:
            self.get_logger().error(f"LR-M020 link: {e}")
            self.sock.close()
            self.sock = None
            return
        if data:
            self._handle(data)

    # ── fake hall ───────────────────────────────────────────────────────────
    def _on_odom(self, m: Odometry) -> None:
        x = m.pose.pose.position.x
        y = m.pose.pose.position.y
        q = m.pose.pose.orientation
        yaw = math.atan2(2 * q.w * q.z, 1 - 2 * q.z * q.z)
        if self._odom_last is not None:
            lx, ly, lyaw = self._odom_last
            ds = math.hypot(x - lx, y - ly)
            ds = math.copysign(ds, m.twist.twist.linear.x or 1.0)
            dyaw = (yaw - lyaw + math.pi) % (2 * math.pi) - math.pi
            mid = self._pose[2] + 0.5 * dyaw
            self._pose[0] += ds * math.cos(mid)
            self._pose[1] += ds * math.sin(mid)
            self._pose[2] += dyaw
        self._odom_last = (x, y, yaw)

    def _fake_scan(self) -> None:
        self._publish(self._fake.scan(*self._pose, beams=541))

    def _publish(self, scan: lrm020.Scan) -> None:
        m = LaserScan()
        now = self.get_clock().now()
        m.header.stamp = now.to_msg()
        m.header.frame_id = self.frame_id
        m.angle_min = scan.angle_min
        m.angle_max = scan.angle_max
        m.angle_increment = scan.angle_increment
        m.time_increment = scan.scan_time / max(1, len(scan.ranges))
        m.scan_time = scan.scan_time
        m.range_min = scan.range_min
        m.range_max = scan.range_max
        m.ranges = [float(r) for r in scan.ranges]
        m.intensities = [float(i) for i in scan.intensities]
        self.pub.publish(m)


def main() -> None:
    rclpy.init()
    node = Lrm020Node()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
