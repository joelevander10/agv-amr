"""Localise on a saved map and feed the map pose to the KIM2A controller.

    ros2 launch kim2a_loc localization.launch.py map:=~/agv-kim2a-controller/localization/maps/kim2a_route.yaml
The map's file stem (kim2a_route) is its name: the controller's virtual tags and the
homepost pose are stored per map name, so a new map needs a new name.
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

SHARE = get_package_share_directory("kim2a_loc")


def _setup(context):
    map_yaml = os.path.expanduser(LaunchConfiguration("map").perform(context))
    if not os.path.isfile(map_yaml):
        raise RuntimeError(f"map:={map_yaml} not found (save one with map_saver_cli after a survey)")
    name = os.path.splitext(os.path.basename(map_yaml))[0]
    params = os.path.join(SHARE, "config", "amcl.yaml")
    return [
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(SHARE, "launch", "common.launch.py")),
            launch_arguments={"mode": "localization", "map_name": name,
                              "maps_dir": os.path.dirname(map_yaml),
                              "lidar_mode": LaunchConfiguration("lidar_mode"),
                              "vehicle": LaunchConfiguration("vehicle")}.items()),
        Node(package="nav2_map_server", executable="map_server", name="map_server", output="screen",
             parameters=[params, {"yaml_filename": map_yaml}]),
        Node(package="nav2_amcl", executable="amcl", name="amcl", output="screen", parameters=[params]),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager",
             name="lifecycle_manager_localization", output="screen", parameters=[params]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("map", description="path to the saved map .yaml"),
        DeclareLaunchArgument("lidar_mode", default_value=""),
        DeclareLaunchArgument("vehicle", default_value=""),
        OpaqueFunction(function=_setup),
    ])
