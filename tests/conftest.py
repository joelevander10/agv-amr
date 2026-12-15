"""Run from the repo root:  python3 -m pytest tests -q   (no hardware needed)"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("AGV_ID", "agv1_kim")


def engineer(client):
    """Log a Flask test client into engineering mode (PIN from the profile) and return it."""
    import config
    r = client.post("/api/hmi/login", json={"pin": config.HMI_ENGINEER_PIN})
    assert r.status_code == 200, r.get_json()
    return client
