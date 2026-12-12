"""
drivers/rfid_tzbot.py — TZBOT TZS-RFID-T0030-B (13.56 MHz, ISO15693) over CAN
==============================================================================
Replaces the Chafon CF821 UHF reader (drivers/rfid_tcp.py) when the profile
says  rfid.TYPE = "tzbot".  The reader sits on the same CAN bus as the MGS1600
(CANable, 500 kbit/s), so it does not open the bus itself: drivers/can_mgs1600.py
hands every frame that looks like a TZBOT frame to state.tzbot_frames and this
driver turns them into tags for state.rfid_queue, exactly like the Chafon
driver did (same tag strings, e.g. "00AC").

Reader settings (TZBOT RFID Tool): interface CAN, CAN 500k, node = TZBOT_NODE
(4), work mode Broadcast, cycle 10 ms. Broadcast is needed: the frames are also
the reader's heartbeat for the watchdog (no frame for 5 s = SYSTEM ERROR).

CAN payload (manual p. 9), standard ID, DLC 8, two frames per cycle:
    frame 01:  01 00 00 STRENGTH D1 D2 D3 D4
    frame 02:  02 00 00 STRENGTH D5 D6 D7 D8
    tag ID = D1<<24 | D2<<16 | D3<<8 | D4; the AGV tag = low 16 bits ("%04X").
A tag is under the reader while STRENGTH > 0. With no tag the reader keeps
sending the LAST ID with STRENGTH 0, so that ID is ignored.

The reader is a CANopen node: after power-on its heartbeat 0x700+node says
PRE-OPERATIONAL (7F) and it sends no data until it gets an NMT start
(0x000: 01 node). drivers/can_mgs1600.py sends that after connecting and again
whenever the heartbeat is not OPERATIONAL (05), e.g. after a reader power cut.

The CAN ID is not in the manual. TZBOT_CAN_ID "auto" accepts the node ID
itself or a CANopen-style ID for that node (0x180/0x200/0x280/0x300/0x380/
0x400/0x480/0x500/0x580 + node), only for frames with the payload above, and
locks on the first one seen (logged: "TZBOT RFID found on CAN ID 0x..."). Set
the number in the profile once it is known.
"""

import asyncio
import logging
import time

import config
from core.rfid_monitor import context as _rfid_context
from drivers.base import SensorDriver

logger = logging.getLogger(__name__)

_BASES = (0x000, 0x180, 0x200, 0x280, 0x300, 0x380, 0x400, 0x480, 0x500, 0x580)


def candidate_ids(node: int, fixed=None) -> set:
    if fixed is not None:
        return {int(fixed)}
    return {b + node for b in _BASES if b + node <= 0x7FF}


def is_tzbot_payload(data: bytes) -> bool:
    return len(data) == 8 and data[0] in (1, 2) and data[1] == 0 and data[2] == 0


def parse_frame(data: bytes):
    """(frame_no, strength, id_part) of a TZBOT frame; id_part = D1..D4 (frame 1)
    or D5..D8 (frame 2) as a 32-bit number."""
    return data[0], data[3], int.from_bytes(data[4:8], "big")


def tag_string(tag_id: int) -> str:
    return "%04X" % (tag_id & 0xFFFF)


class TzbotRFIDReader(SensorDriver):

    def __init__(self):
        super().__init__("RFID TZBOT (CAN)")
        self.can_id = None          # locked CAN ID
        self._pass = None           # [tag, reads, first_t, last_t, best_strength]

    async def run(self, state):
        q = state.tzbot_frames
        mon = state.rfid_monitor
        silent_s = 1.0
        linked = False
        last_emit = {}              # tag -> monotonic time of the last put into rfid_queue
        if not config.CAN_ENABLED:
            logger.error("[TZBOT] rfid.TYPE is tzbot but CAN is disabled - the reader is on the CAN bus, "
                         "enable CAN (features.CAN_ENABLED)")
        logger.info("[TZBOT] waiting for the reader on CAN (node %d, ID %s)", config.RFID_TZBOT_NODE,
                    "auto" if config.RFID_TZBOT_CAN_ID is None else "0x%03X" % config.RFID_TZBOT_CAN_ID)
        while True:
            try:
                t_rx, cid, data = await asyncio.wait_for(q.get(), timeout=silent_s)
            except asyncio.TimeoutError:
                if linked:
                    linked = False
                    logger.warning("[TZBOT] no frame from the reader for %.0f s (CAN ID 0x%03X)",
                                   silent_s, self.can_id or 0)
                    if mon is not None:
                        mon.link_down(time.monotonic(), "no TZBOT frame for 1 s (power, CAN wiring, "
                                                        "Broadcast mode?)")
                self._flush_pass()
                continue

            if self.can_id is None and data[0] != 1:
                self._record_rx()                # frame 02 (may have its own ID): alive, no lock
                continue
            if self.can_id is None:
                self.can_id = cid
                logger.info("[TZBOT] TZBOT RFID found on CAN ID 0x%03X - set rfid.TZBOT_CAN_ID to %d "
                            "in the profile to fix it", cid, cid)
                try:
                    from core import can_monitor
                    can_monitor.NAMES[cid] = "TZBOT RFID"
                except Exception:
                    pass
            elif cid != self.can_id:
                if data[0] == 2:
                    self._record_rx()            # frame 02 on its own ID (e.g. TPDO2)
                continue                         # else: another node with the same payload shape
            if not linked:
                linked = True
                if mon is not None:
                    mon.link_up(time.monotonic(), "CAN ID 0x%03X (node %d)" % (cid, config.RFID_TZBOT_NODE))
            self._record_rx()                    # every frame = the reader is alive (watchdog)

            no, strength, part = parse_frame(data)
            now = time.monotonic()
            if no != 1:
                if mon is not None:
                    mon.on_raw(now, data, "frame 02 (D5-D8)")
                continue
            if strength == 0:                    # no tag (the ID is the last one, stale)
                if mon is not None:
                    mon.on_raw(now, data, "no tag (last ID %s)" % tag_string(part))
                if self._pass is not None and now - self._pass[3] > 0.3:
                    self._flush_pass()           # tag gone for 0.3 s: pass over
                continue

            tag = tag_string(part)
            if mon is not None:
                mon.on_read(now, tag, "%08X" % part, strength, 1, 0, _rfid_context(state),
                            frame=bytes(data), note=f"tag {tag} strength {strength}")
            # Into the queue at most every EMIT_S per tag (the reader sends a
            # frame every cycle while the tag is there); the sequences have
            # their own cooldowns, like with the Chafon reader.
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
        logger.info("RFID %s passed: %d frames in %.2f s, best strength %d/28", p[0], p[1], p[3] - p[2], p[4])


# ── Module-level shim ────────────────────────────────────────────────────────

_instance = TzbotRFIDReader()

async def rfid_reader(state):
    await _instance.run(state)
