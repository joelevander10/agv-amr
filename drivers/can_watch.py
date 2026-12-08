"""
drivers/can_watch.py — save a CAN snapshot when the AGV stops
=============================================================
Runs beside the drivers. Every 50 ms it asks core.can_monitor.StopDetector
whether the AGV just stopped (left RUNNING, EMERGENCY, SYSTEM ERROR, tape lost or
MGS1600 sensor failure while RUNNING, or the CAN bus went silent). Then it waits
POST_S seconds — so the file also shows what the bus did right after the stop —
and writes the last BUFFER_S seconds of frames to logs/can/ (CAN page: SNAPSHOTS).
Several triggers inside one wait are merged into one file.
"""

import asyncio
import logging
import time

import config
from core.can_monitor import StopDetector, save_snapshot

logger = logging.getLogger(__name__)


def _context(state) -> str:
    s = state.latest_sensor or {}
    return (f"mode {state.current_mode}, speed {state.speed_mode}, emergency {state.emergency_active}, "
            f"system error {state.system_error}, last tag {state.latest_rfid_tag}, "
            f"sensor L {s.get('left_mm')} R {s.get('right_mm')} mm tape {s.get('tape_detected')} "
            f"fail {s.get('sensor_failure')}")


async def can_watch(state):
    mon = state.can_monitor
    if mon is None:
        return
    det = StopDetector()
    pending = []          # reasons waiting for the post-trigger window
    due = None
    while True:
        now = time.monotonic()
        s = state.latest_sensor or {}
        reasons = det.update(state.current_mode, state.emergency_active, state.system_error,
                             s.get("tape_detected"), s.get("sensor_failure"), mon.check_silence(now))
        for r in reasons:
            mon.event(now, f"trigger: {r}")
            if not pending:
                due = now + config.CAN_MON_POST_S
            pending.append(r)
        if pending and now >= due:
            reason = " + ".join(dict.fromkeys(pending))
            try:
                name = save_snapshot(mon, config.CAN_MON_FOLDER, reason, _context(state), config.CAN_MON_KEEP)
                state.can_snapshots_last = name
                logger.info("[CAN] snapshot saved: %s (%s)", name, reason)
            except OSError as e:
                logger.error("[CAN] snapshot not saved: %s", e)
            pending, due = [], None
        await asyncio.sleep(0.05)
