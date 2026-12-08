"""bridge_node: the sidecar's link to the KIM2A controller.

    UDP odom (controller, ~50 Hz)  -> /odom_wheels (nav_msgs/Odometry, twist for the EKF)
    TF map -> base_footprint       -> UDP pose to the controller (pose_hz), with a health state
    /amcl_pose covariance          -> health (kim2a_loc.health): READY / CHECKING / LOST
    UDP commands                   -> set_home: save this map position as the homepost
                                      at_home: the AGV stands at the homepost: seed AMCL there
                                      home_reached: a run ended at the homepost: re-seed if not READY
    /kim2a/loc_state (std_msgs/String, JSON) for `ros2 topic echo`

mode:=mapping while slam_toolbox surveys (state MAPPING, never used by the controller),
mode:=localization with a saved map (map_name = the map's file stem).
"""

from __future__ import annotations

import json
import math
import os
import socket

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String
from tf2_ros import Buffer, TransformException, TransformListener

from kim2a_loc import home_pose, loc_link
from kim2a_loc.diff_odom import DiffOdom, body_speed
from kim2a_loc.health import Health, Limits


def _yaw(q) -> float:
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


class BridgeNode(Node):
    def __init__(self) -> None:
        super().__init__("kim2a_bridge")
        p = self.declare_parameter
        self.mode = p("mode", "localization").value
        self.map_name = p("map_name", "").value or ("mapping" if self.mode == "mapping" else "")
        self.maps_dir = os.path.expanduser(p("maps_dir", "~/agv-kim2a-controller/localization/maps").value)
        self.controller_host = p("controller_host", "127.0.0.1").value
        self.odom_port = int(p("odom_port", 47801).value)
        self.pose_port = int(p("pose_port", 47802).value)
        self.r = float(p("wheel_radius_m", 0.09).value)
        self.track = float(p("track_m", 0.46).value)
        self.base_frame = p("base_frame", "base_footprint").value
        self.odom_frame = p("odom_frame", "odom").value
        self.map_frame = p("map_frame", "map").value
        pose_hz = float(p("pose_hz", 20.0).value)
        lim = Limits(good_xy_m=float(p("good_xy_m", 0.10).value),
                     good_yaw_rad=math.radians(float(p("good_yaw_deg", 5.0).value)),
                     lost_xy_m=float(p("lost_xy_m", 0.30).value),
                     lost_yaw_rad=math.radians(float(p("lost_yaw_deg", 15.0).value)),
                     confirm_n=int(p("confirm_n", 5).value), lost_s=float(p("lost_s", 1.0).value),
                     silent_m=float(p("silent_m", 3.0).value))
        self.health = Health(lim, mapping=(self.mode == "mapping"))
        self.home_file = os.path.join(self.maps_dir, "home_poses.json")

        self.odom = DiffOdom(self.r, self.track)
        self._last_dist = None
        self.sigma = (0.0, 0.0, 0.0)
        self.odom_rx = 0
        self.bad = 0

        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.bind(("127.0.0.1" if self.controller_host in ("127.0.0.1", "localhost") else "0.0.0.0", self.odom_port))
        self.rx.setblocking(False)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.pub_odom = self.create_publisher(Odometry, "/odom_wheels", 20)
        self.pub_init = self.create_publisher(PoseWithCovarianceStamped, "/initialpose", 5)
        self.pub_state = self.create_publisher(String, "/kim2a/loc_state", 5)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._on_amcl, 10)
        self.create_timer(0.005, self._poll_udp)
        self.create_timer(1.0 / pose_hz, self._send_pose)
        self.create_timer(1.0, self._publish_state)
        self.get_logger().info(f"mode {self.mode}, map {self.map_name!r}; odom <- :{self.odom_port}, "
                               f"pose -> {self.controller_host}:{self.pose_port}")

    # ── from the controller ─────────────────────────────────────────────────
    def _poll_udp(self) -> None:
        for _ in range(50):
            try:
                data, _addr = self.rx.recvfrom(2048)
            except BlockingIOError:
                return
            except OSError as e:
                self.get_logger().warning(f"udp: {e}", throttle_duration_sec=5.0)
                return
            try:
                msg = loc_link.decode(data)
            except loc_link.LinkError as e:
                self.bad += 1
                self.get_logger().warning(f"bad datagram: {e}", throttle_duration_sec=5.0)
                continue
            if msg["t"] == "odom":
                self._on_odom(msg)
            elif msg["t"] == "cmd":
                self._on_cmd(msg["name"])

    def _on_odom(self, m: dict) -> None:
        self.odom_rx += 1
        if not m["ok"]:
            return
        x, y, yaw = self.odom.update(m["l"], m["r"])
        body = body_speed(m["vl"], m["vr"], self.r, self.track)
        dist = 0.5 * (m["l"] + m["r"]) * self.r
        if self._last_dist is not None:
            self.health.travelled(dist - self._last_dist)
        self._last_dist = dist
        o = Odometry()
        o.header.stamp = self.get_clock().now().to_msg()
        o.header.frame_id = self.odom_frame
        o.child_frame_id = self.base_frame
        o.pose.pose.position.x, o.pose.pose.position.y = x, y
        o.pose.pose.orientation.z, o.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        o.pose.covariance[0] = o.pose.covariance[7] = o.pose.covariance[35] = 1e3
        o.twist.twist.linear.x = body.v
        o.twist.twist.angular.z = body.w
        o.twist.covariance[0] = 0.0004
        o.twist.covariance[7] = 1e-6       # no sideways slip on a differential drive
        o.twist.covariance[35] = 0.004
        for i in (14, 21, 28):
            o.twist.covariance[i] = 1e3
        self.pub_odom.publish(o)

    def _on_cmd(self, name: str) -> None:
        if name == "set_home":
            pose = self._map_pose()
            if pose is None:
                self.get_logger().error("set_home: no map position (is a map running?)")
                return
            if self.health.state not in ("READY", "MAPPING"):
                self.get_logger().error(f"set_home refused: localisation is {self.health.state}")
                return
            home_pose.save(self.home_file, self.map_name, *pose)
            self.get_logger().info(f"homepost saved for map {self.map_name!r}: "
                                   f"x {pose[0]:.3f} y {pose[1]:.3f} yaw {math.degrees(pose[2]):.1f}°")
        elif name == "at_home":
            self._seed("operator: AGV at the homepost")
        elif name == "home_reached" and self.health.state not in ("READY", "MAPPING"):
            self._seed("run ended at the homepost")

    def _seed(self, why: str) -> None:
        if self.mode != "localization":
            return
        try:
            home = home_pose.get(self.home_file, self.map_name)
        except (OSError, ValueError) as e:
            self.get_logger().error(f"homepost pose unreadable: {e}")
            return
        if home is None:
            # slam_toolbox puts the map origin where the survey started, and every
            # survey starts at the homepost (conversion guide, mapping): so until the
            # operator saves it, the homepost is the origin.
            home = (0.0, 0.0, 0.0)
            self.get_logger().warning(f"no homepost saved for map {self.map_name!r}: using the map origin "
                                      "(where the survey started). Save it on the LOC page once READY.")
        x, y, yaw = home
        m = PoseWithCovarianceStamped()
        m.header.stamp = self.get_clock().now().to_msg()
        m.header.frame_id = self.map_frame
        m.pose.pose.position.x, m.pose.pose.position.y = x, y
        m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        m.pose.covariance[0] = m.pose.covariance[7] = 0.05 ** 2
        m.pose.covariance[35] = math.radians(3.0) ** 2
        self.pub_init.publish(m)
        self.health.seeded(why)
        self.get_logger().info(f"AMCL seeded at the homepost ({why})")

    # ── to the controller ───────────────────────────────────────────────────
    def _on_amcl(self, m: PoseWithCovarianceStamped) -> None:
        c = m.pose.covariance
        self.sigma = (math.sqrt(max(c[0], 0.0)), math.sqrt(max(c[7], 0.0)), math.sqrt(max(c[35], 0.0)))
        if self.health.state == "NO_MAP":
            self.health.seeded("AMCL publishing (initial pose from elsewhere)")
        now = self.get_clock().now().nanoseconds * 1e-9
        self.health.amcl_update(now, *self.sigma)

    def _map_pose(self):
        try:
            t = self.tf_buffer.lookup_transform(self.map_frame, self.base_frame, Time())
        except TransformException:
            return None
        tr = t.transform
        return tr.translation.x, tr.translation.y, _yaw(tr.rotation)

    def _send_pose(self) -> None:
        pose = self._map_pose()
        if pose is None:
            if self.mode == "localization":
                self.health.tf_missing("no map -> base_footprint transform")
            state = self.health.state if self.health.state != "READY" else "LOST"
            pose = (0.0, 0.0, 0.0)
        else:
            state = self.health.state
        try:
            self.tx.sendto(loc_link.pose(self.get_clock().now().nanoseconds * 1e-9, *pose, *self.sigma,
                                         state, self.map_name, self.health.detail),
                           (self.controller_host, self.pose_port))
        except OSError as e:
            self.get_logger().warning(f"pose not sent: {e}", throttle_duration_sec=5.0)

    def _publish_state(self) -> None:
        self.pub_state.publish(String(data=json.dumps({
            "state": self.health.state, "detail": self.health.detail, "map": self.map_name,
            "sigma": [round(v, 4) for v in self.sigma], "odom_rx": self.odom_rx, "bad": self.bad,
            "odom_resets": self.odom.resets})))


def main() -> None:
    rclpy.init()
    node = BridgeNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
