"""Tests for the semi-trackless additions. Run from the repo root:  python3 -m pytest tests -q
No hardware, no ROS: the sidecar's pure modules are imported from its source folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "localization", "ros2_ws", "src", "kim2a_loc"))
os.environ.setdefault("AGV_ID", "agv1_kim")
