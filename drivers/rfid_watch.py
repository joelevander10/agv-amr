"""
drivers/rfid_watch.py — RFID pass log and snapshots
===================================================
Runs beside the drivers. Every 100 ms it closes the tag passes of
core.rfid_monitor.RfidMonitor (a tag not read for PASS_GAP_S), appends them to
the day's CSV (logs/rfid/passes_YYYYMMDD.csv) and, for a WEAK pass (WEAK_READS
reads or fewer) or a lost reader link, saves a snapshot of the last BUFFER_S
seconds to logs/rfid/ (RFID page: SNAPSHOTS). Triggers within POST_S seconds
are merged into one file.
"""

import asyncio
import logging
import time

import config
from core.rfid_monitor import append_passes_csv, save_snapshot

logger = logging.getLogger(__name__)


def _context(state) -> str:
    return (f"mode {state.current_mode}, speed {state.speed_mode}, target {state.target_speed:.2f} m/s, "
            f"branch {state.selected_fork_target}, last tag {state.latest_rfid_tag}")


async def rfid_watch(state):
    mon = state.rfid_monitor
    if mon is None:
        return
    lost_seen = mon.counts["link_lost"]
    pending, due = [], None
    while True:
        now = time.monotonic()
        mon.tick(now)
        done = mon.take_finished()
        if done:
            try:
                append_passes_csv(config.RFID_MON_FOLDER, done, config.RFID_MON_KEEP_DAYS)
            except OSError as e:
                logger.error("[RFID] pass log not written: %s", e)
        reasons = []
        if config.RFID_MON_SNAPSHOT_WEAK:
            reasons += [f"weak pass {p['tag']} {p['reads']} read" for p in done if p["weak"]]
        if mon.counts["link_lost"] > lost_seen:
            lost_seen = mon.counts["link_lost"]
            reasons.append("reader link lost")
        if reasons:
            if not pending:
                due = now + config.RFID_MON_POST_S
            pending += reasons
        if pending and now >= due:
            reason = " + ".join(dict.fromkeys(pending))
            try:
                name = save_snapshot(mon, config.RFID_MON_FOLDER, reason, _context(state), config.RFID_MON_KEEP)
                state.rfid_snapshots_last = name
                logger.info("[RFID] snapshot saved: %s (%s)", name, reason)
            except OSError as e:
                logger.error("[RFID] snapshot not saved: %s", e)
            pending, due = [], None
        await asyncio.sleep(0.1)
