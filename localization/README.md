# localization/ — the map sidecar of the semi-trackless AGV KIM2A

ROS 2 Jazzy workspace (`ros2_ws/src/kim2a_loc`): Wonsor LR-M020 scan, WitMotion IMU, EKF,
slam_toolbox mapping, AMCL localisation, and the UDP link to the KIM2A controller.
The controller keeps driving on the tape; this sidecar only says where the AGV is on the map.

Everything — install, desk test, commissioning, modes, open items — is in
[`docs/SEMI_TRACKLESS.md`](../docs/SEMI_TRACKLESS.md).

| | |
|---|---|
| `install.sh` | ROS 2 Jazzy + packages, builds the workspace |
| `ros2_ws/src/kim2a_loc/launch/` | `mapping.launch.py`, `localization.launch.py` (+ `common.launch.py`) |
| `ros2_ws/src/kim2a_loc/config/vehicle.yaml` | lidar/IMU position and ports — **measure and edit** |
| `tools/fake_controller.py` | desk test without the AGV |
| `kim2a-loc.service`, `99-kim2a.rules` | systemd unit and udev rule |
| `maps/` | saved maps and `home_poses.json` (not in git) |
