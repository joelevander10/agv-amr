"""Sidecar base: TFs, the controller bridge, IMU, LR-M020, EKF. Included by mapping/localization.

    ros2 launch kim2a_loc common.launch.py mode:=localization map_name:=kim2a_route
Settings come from config/vehicle.yaml (or vehicle:=/path/to/vehicle.yaml).
"""

import math
import os

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

SHARE = get_package_share_directory("kim2a_loc")


def _setup(context):
    cfg = LaunchConfiguration
    vpath = cfg("vehicle").perform(context) or os.path.join(SHARE, "config", "vehicle.yaml")
    with open(vpath) as f:
        v = yaml.safe_load(f)
    las, imu, link, hl = v["laser"], v["imu"], v["link"], v["health"]
    mode = cfg("mode").perform(context)
    lidar_mode = cfg("lidar_mode").perform(context) or las["mode"]
    tf = lambda child, x, y, z, yaw: Node(  # noqa: E731
        package="tf2_ros", executable="static_transform_publisher", name=f"tf_{child}",
        arguments=["--x", str(x), "--y", str(y), "--z", str(z), "--yaw", str(yaw),
                   "--frame-id", "base_footprint", "--child-frame-id", child])
    return [
        tf("laser", las["x"], las["y"], las["z"], math.radians(las["yaw_deg"])),
        tf("imu_link", imu["x"], imu["y"], imu["z"], 0.0),
        Node(package="kim2a_loc", executable="bridge_node", name="kim2a_bridge", output="screen",
             parameters=[{"mode": mode, "map_name": cfg("map_name").perform(context),
                          "maps_dir": cfg("maps_dir").perform(context),
                          "controller_host": link["controller_host"], "odom_port": link["odom_port"],
                          "pose_port": link["pose_port"], "wheel_radius_m": v["wheel_radius_m"],
                          "track_m": v["track_m"], "good_xy_m": hl["good_xy_m"], "good_yaw_deg": hl["good_yaw_deg"],
                          "lost_xy_m": hl["lost_xy_m"], "lost_yaw_deg": hl["lost_yaw_deg"],
                          "confirm_n": hl["confirm_n"], "lost_s": hl["lost_s"], "silent_m": hl["silent_m"]}]),
        Node(package="kim2a_loc", executable="wit_imu_node", name="kim2a_imu", output="screen",
             parameters=[{"port": imu["port"], "baud": imu["baud"], "gyro_sign": imu["gyro_sign"]}]),
        Node(package="kim2a_loc", executable="lrm020_node", name="lrm020", output="screen",
             parameters=[{"mode": lidar_mode, "host": las["host"], "port": las["port"],
                          "local_port": las.get("local_port", 0), "upside_down": las["upside_down"]}]),
        Node(package="robot_localization", executable="ekf_node", name="ekf_odom", output="screen",
             parameters=[os.path.join(SHARE, "config", "ekf.yaml")]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("mode", default_value="localization", description="localization | mapping"),
        DeclareLaunchArgument("map_name", default_value=""),
        DeclareLaunchArgument("maps_dir", default_value=os.path.expanduser("~/agv-kim2a-controller/localization/maps")),
        DeclareLaunchArgument("vehicle", default_value=""),
        DeclareLaunchArgument("lidar_mode", default_value="", description="override vehicle.yaml laser.mode"),
        OpaqueFunction(function=_setup),
    ])
