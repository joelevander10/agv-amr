"""
drivers/rfid_tzbot.py — TZBOT TZS-RFID-T0030-B (13.56 MHz, ISO15693) over CAN
==============================================================================
Replaces the Chafon CF821 UHF reader (drivers/rfid_tcp.py) when the profile
says  rfid.TYPE = "tzbot".  The reader sits on the same CAN bus as the MGS1600
(CANable, 500 kbit/s), so it does not open the bus itself: drivers/can_mgs1600.py
hands its frames to state.tzbot_frames and this driver turns them into tags for
state.rfid_queue, exactly like the Chafon driver did (same tag strings, "00AC").

Reader settings (TZBOT RFID Tool): interface CAN, CAN 500k, node = TZBOT_NODE
(4), work mode Broadcast, cycle 10 ms. Broadcast is needed: the frames are also
the reader's heartbeat for the watchdog (no frame for 5 s = SYSTEM ERROR).

The reader is a CANopen node. After power-on it is PRE-OPERATIONAL (heartbeat
0x700+node = 7F) and sends nothing until it gets an NMT start (0x000: 01 node);
drivers/can_mgs1600.py sends that after connecting and whenever the heartbeat
is not 05 (OPERATIONAL). Then, every cycle (measured on the bench, 2026-12-12 -
the 8-byte layout in the manual is NOT what the reader sends):

    0x180+node  [4]  D1 D2 D3 D4   tag ID, big endian (the last one read; it
                                   stays when the tag is gone)
    0x280+node  [1]  STRENGTH      0 = no tag, up to 0x18-0x1C with a tag
    0x380+node  [4]  COUNTER       big endian, +1 for every new tag detection

A tag is under the reader while STRENGTH > 0; the AGV tag = low 16 bits of the
ID as "%04X". Short dips of STRENGTH to 0 while a tag is held are normal.

The three frames of one cycle come one after another, so when a NEW tag
arrives the first STRENGTH > 0 can come before the ID frame with its ID. To
never report the previous (stale) ID for the new tag, a tag counts only after
an ID frame has arrived since STRENGTH rose from 0 and since the COUNTER last
changed ("fresh"); that costs at most one cycle (10 ms).
"""

import asyncio
import logging
import time

import config
from core.rfid_monitor import context as _rfid_context
from drivers.base import SensorDriver

logger = logging.getLogger(__name__)


def pdo_ids(node: int) -> dict:
    """CAN ID -> what it carries."""
    return {0x180 + node: "id", 0x280 + node: "strength", 0x380 + node: "count"}


def tag_string(tag_id: int) -> str:
    return "%04X" % (tag_id & 0xFFFF)


class TzbotRFIDReader(SensorDriver):

    def __init__(self):
        super().__init__("RFID TZBOT (CAN)")
        self.last_id = None         # last tag ID from 0x180+node
        self.count = None           # detection counter from 0x380+node
        self._pass = None           # [tag, frames, first_t, last_t, best_strength]
        self._strength = 0          # last strength
        self._fresh = False         # an ID frame arrived since the tag (re)appeared
        self.active = True          # False = frames are dropped (TZBOT_INTERFACE "auto" while on RS485)

    async def run(self, state):
        q = state.tzbot_frames
        mon = state.rfid_monitor
        node = config.RFID_TZBOT_NODE
        kinds = pdo_ids(node)
        silent_s = 1.0
        linked = False
        last_emit = {}              # tag -> monotonic time of the last put into rfid_queue
        if not config.CAN_ENABLED:
            logger.error("[TZBOT] rfid.TYPE is tzbot but CAN is disabled - the reader is on the CAN bus, "
                         "enable CAN (features.CAN_ENABLED)")
        logger.info("[TZBOT] waiting for the reader on CAN (node %d: IDs 0x%03X / 0x%03X / 0x%03X)",
                    node, 0x180 + node, 0x280 + node, 0x380 + node)
        while True:
            try:
                t_rx, cid, data = await asyncio.wait_for(q.get(), timeout=silent_s)
            except asyncio.TimeoutError:
                if linked and not self.active:
                    linked = False
                elif linked:
                    linked = False
                    logger.warning("[TZBOT] no frame from the reader for %.0f s", silent_s)
                    if mon is not None:
                        mon.link_down(time.monotonic(), "no TZBOT frame for 1 s (power, CAN wiring, "
                                                        "Broadcast mode, not started?)")
                self._flush_pass()
                continue

            kind = kinds.get(cid)
            if kind is None or not self.active:
                continue
            now = time.monotonic()
            if not linked:
                linked = True
                logger.info("[TZBOT] reader sending on CAN (node %d)", node)
                if mon is not None:
                    mon.link_up(now, "CAN node %d (0x%03X)" % (node, 0x180 + node))
            self._record_rx()                    # every frame = the reader is alive (watchdog)

            if kind == "id":
                if len(data) >= 4:
                    self.last_id = int.from_bytes(data[:4], "big")
                    self._fresh = True
                continue
            if kind == "count":
                if len(data) >= 4:
                    c = int.from_bytes(data[:4], "big")
                    if self.count is not None and c != self.count:
                        logger.debug("[TZBOT] new tag detection #%d", c)
                        self._fresh = False      # new tag: wait for its ID frame
                    self.count = c
                continue

            # kind == "strength"
            strength = data[0] if data else 0
            if strength > 0 and self._strength == 0:
                self._fresh = False              # tag (re)appeared: wait for the ID frame
            self._strength = strength
            state.tzbot_live = {"id": self.last_id, "strength": strength, "fresh": self._fresh,
                                "count": self.count, "t": time.time()}
            if strength > 0 and self.last_id is not None and not self._fresh:
                continue                         # ID of this tag not seen yet (<= 1 cycle)
            if strength == 0 or self.last_id is None:   # no tag (the ID is the last one, stale)
                if mon is not None:
                    mon.on_raw(now, bytes(data), "no tag (last ID %s)" % (
                        tag_string(self.last_id) if self.last_id is not None else "-"))
                if self._pass is not None and now - self._pass[3] > 0.3:
                    self._flush_pass()           # tag gone for 0.3 s: pass over
                continue

            tag = tag_string(self.last_id)
            if mon is not None:
                mon.on_read(now, tag, "%08X" % self.last_id, strength, 1, 0, _rfid_context(state),
                            frame=bytes(data), note=f"tag {tag} strength {strength}")
            # Into the queue at most every EMIT_S per tag (the reader reports
            # every cycle while the tag is there); the sequences have their own
            # cooldowns, like with the Chafon reader.
            if now - last_emit.get(tag, -1e9) >= config.RFID_TZBOT_EMIT_S:
                last_emit[tag] = now
                state.rfid_queue.put_nowait(tag)
            self._count_pass(tag, strength, now)

    # ── pass log: "RFID 00AC passed: N frames in T s" (like the Chafon driver) ──
    def _count_pass(self, tag, strength, now):
        p = self._pass
        if p is not None and p[0] == tag and now - p[3] <= 0.3:
            p[1] += 1
            p[3] = now
            p[4] = max(p[4], strength)
            return
        self._flush_pass()
        self._pass = [tag, 1, now, now, strength]
        logger.info("RFID tag read: %s (dec=%d)", tag, int(tag, 16))

    def _flush_pass(self):
        p = self._pass
        if p is None:
            return
        self._pass = None
        logger.info("RFID %s passed: %d frames in %.2f s, best strength %d", p[0], p[1], p[3] - p[2], p[4])


# ── Module-level shim ────────────────────────────────────────────────────────

_instance = TzbotRFIDReader()

async def rfid_reader(state):
    await _instance.run(state)
