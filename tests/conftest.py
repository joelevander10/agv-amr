"""Run from the repo root:  python3 -m pytest tests -q   (no hardware needed)"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("AGV_ID", "agv1_kim")
