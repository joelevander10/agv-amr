"""Survey: build a map while driving the route (in MANUAL, or AUTO on the tape).

    ros2 launch kim2a_loc mapping.launch.py
    # ... drive the whole route, every line, back to the homepost ...
    ros2 run nav2_map_server map_saver_cli -f ~/agv-kim2a-controller/localization/maps/kim2a_route
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

SHARE = get_package_share_directory("kim2a_loc")


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("lidar_mode", default_value=""),
        DeclareLaunchArgument("vehicle", default_value=""),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(SHARE, "launch", "common.launch.py")),
            launch_arguments={"mode": "mapping", "map_name": "mapping",
                              "lidar_mode": LaunchConfiguration("lidar_mode"),
                              "vehicle": LaunchConfiguration("vehicle")}.items()),
        Node(package="slam_toolbox", executable="async_slam_toolbox_node", name="slam_toolbox",
             output="screen", parameters=[os.path.join(SHARE, "config", "slam_mapping.yaml")]),
    ])
