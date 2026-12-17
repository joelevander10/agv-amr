# Source this in a shell that will run HARDWARE launches (drivers/mapping/nav
# with sim:=false). amr_bringup.domains enforces it: a hardware launch in any
# other domain refuses to start. ~/.bashrc sources this by default on the vehicle.
export ROS_DOMAIN_ID=10
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
# The repo this file belongs to (2026-12-17): ~/agv_can normally, or a second clone such as the
# Wonsor trial's ~/agv_wonsor - each one uses its own code, never the other's.
AMR_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export CYCLONEDDS_URI="file://$AMR_REPO/amr_ws/src/amr_bringup/config/cyclonedds-local.xml"

# The vehicle profile every node loads (agv_core.config). This repo is the AMR QR's.
export AGV_PROFILE="${AGV_PROFILE:-amr-qr-01}"

# The vehicle library at the repo root, so `ros2 run amr_base drive_node` and a
# bare `python3 -c "from agv_core import config"` resolve the same code. The
# service does this for itself in deploy/amr-launch.sh.
export PYTHONPATH="$AMR_REPO${PYTHONPATH:+:$PYTHONPATH}"
