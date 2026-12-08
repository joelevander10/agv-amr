"""wit_imu_node: WitMotion serial IMU -> /imu/data (yaw rate only, gyro bias removed).

The EKF takes the yaw RATE (ekf.yaml), not the unit's own yaw. The bias is
measured whenever the wheels are still (from /odom_wheels), as on AMR New Gen,
and nothing is published until the first bias window is done: after power-on,
leave the AGV untouched for a few seconds.
"""

from __future__ import annotations

import time

import rclpy
import serial
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import Imu

from kim2a_loc.gyro_bias import BiasEstimator
from kim2a_loc.wit_imu import WitParser, YawRateSource


class WitImuNode(Node):
    def __init__(self) -> None:
        super().__init__("kim2a_imu")
        p = self.declare_parameter
        self.port = p("port", "/dev/kim2a_imu").value
        self.baud = int(p("baud", 115200).value)
        self.frame_id = p("frame_id", "imu_link").value
        self.parser = WitParser()
        self.rate = YawRateSource(sign=float(p("gyro_sign", 1.0).value))
        self.bias = BiasEstimator(window_s=float(p("bias_window_s", 2.0).value))
        self._still = False
        self._odom_t = 0.0
        self.ser = None
        self.pub = self.create_publisher(Imu, "/imu/data", 50)
        self.create_subscription(Odometry, "/odom_wheels", self._on_odom, 20)
        self.create_timer(0.005, self._poll)
        self.create_timer(2.0, self._report)

    def _on_odom(self, m: Odometry) -> None:
        self._odom_t = time.monotonic()
        self._still = abs(m.twist.twist.linear.x) < 0.003 and abs(m.twist.twist.angular.z) < 0.005

    def _open(self) -> bool:
        if self.ser is not None:
            return True
        try:
            self.ser = serial.Serial(self.port, self.baud, timeout=0)
            self.get_logger().info(f"IMU on {self.port} @ {self.baud}")
            return True
        except (serial.SerialException, OSError) as e:
            self.get_logger().error(f"IMU {self.port}: {e}", throttle_duration_sec=5.0)
            return False

    def _poll(self) -> None:
        if not self._open():
            return
        try:
            data = self.ser.read(512)
        except (serial.SerialException, OSError) as e:
            self.get_logger().error(f"IMU read: {e}")
            self.ser.close()
            self.ser = None
            return
        if not data:
            return
        t = time.monotonic()
        still = self._still and (t - self._odom_t) < 0.2
        for f in self.parser.feed(data, t):
            yr = self.rate.offer(f)
            if yr is None:
                continue
            wz = self.bias.update(yr.t, yr.wz_rad_s, still)
            if wz is None:
                continue
            m = Imu()
            m.header.stamp = self.get_clock().now().to_msg()
            m.header.frame_id = self.frame_id
            m.orientation_covariance[0] = -1.0           # no orientation
            m.linear_acceleration_covariance[0] = -1.0   # not used
            m.angular_velocity.z = wz
            m.angular_velocity_covariance[0] = m.angular_velocity_covariance[4] = 1e3
            m.angular_velocity_covariance[8] = 0.0004
            self.pub.publish(m)

    def _report(self) -> None:
        if not self.bias.calibrated:
            self.get_logger().info("waiting for a still period to measure the gyro bias",
                                   throttle_duration_sec=10.0)


def main() -> None:
    rclpy.init()
    node = WitImuNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
