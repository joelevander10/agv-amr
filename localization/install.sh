#!/usr/bin/env bash
# Install ROS 2 Jazzy (Ubuntu 24.04) + the packages the map sidecar needs, then build it.
# Run from the repository root:  bash localization/install.sh
set -euo pipefail
. /etc/os-release
[ "$VERSION_ID" = "24.04" ] || { echo "Ubuntu 24.04 is required for ROS 2 Jazzy (found $VERSION_ID)"; exit 1; }
if [ ! -d /opt/ros/jazzy ]; then
  sudo apt update && sudo apt install -y software-properties-common curl
  sudo add-apt-repository universe -y
  V=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F tag_name | awk -F\" '{print $4}')
  curl -L -o /tmp/ros2-apt-source.deb "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${V}/ros2-apt-source_${V}.${VERSION_CODENAME}_all.deb"
  sudo dpkg -i /tmp/ros2-apt-source.deb
fi
sudo apt update
sudo apt install -y ros-jazzy-ros-base ros-dev-tools ros-jazzy-robot-localization ros-jazzy-slam-toolbox \
  ros-jazzy-nav2-map-server ros-jazzy-nav2-amcl ros-jazzy-nav2-lifecycle-manager ros-jazzy-tf2-ros \
  python3-serial python3-yaml
source /opt/ros/jazzy/setup.bash
cd "$(dirname "$0")/ros2_ws"
colcon build --symlink-install
echo "Built. Add to ~/.bashrc:  source /opt/ros/jazzy/setup.bash && source $(pwd)/install/setup.bash"
