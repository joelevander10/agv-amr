"""
drivers/rfid_tzbot_serial.py — TZBOT TZS-RFID-T0030-B over RS485 (instead of CAN)
==================================================================================
Profile: rfid.TYPE "tzbot" + rfid.TZBOT_INTERFACE "rs485". One USB-RS485 adapter
on the reader's yellow (A) / green (B) / blue (GND) wires does both jobs: reading
tags and writing tag IDs from the RFID page. The CAN wires (pink / brown) are
not used.

Reader settings (TZBOT RFID Tool): Select Interface "RS485 Mode", baud 38400
(9600 / 19200 also work, fewer reads per pass), Node ID = TZBOT_RS485_ADDR,
work mode Broadcast (or Poll, see below), cycle 10 ms, Save.

TZBOT_RS485_MODE "broadcast" (default): the reader sends by itself every cycle
(manual p.10, "Broadcast Mode"), 16 bytes:

    AA 53 29 01  NODE  STATE  STRENGTH  D1 D2 D3 D4 D5 D6 D7 D8  AE
    STRENGTH 0-28; ID = D1..D4 big endian (the last tag read; it stays when the
    tag is gone). The manual says STATE 0 = tag, 1 = no tag, but the reader on
    AGV1 sends STATE 0 with no tag too (2026-12-16: stale ID 0000 read 1136x),
    so - as on CAN - a tag is under the reader only while STRENGTH > 0.

TZBOT_RS485_MODE "poll": Modbus RTU, function 04, slave TZBOT_RS485_ADDR,
input registers 1000-1010 (manual p.10, "Poll Mode - ModBus"): 1001 state,
1002 strength, 1003-1010 D1..D8; asked every TZBOT_POLL_S.

The baud is found by itself: the profile's TZBOT_SERIAL_BAUD first, then
9600 / 19200 / 38400 / 57600 / 115200, the first one with valid frames wins.
Writing (Set ID, core/tzbot_writer.py) goes over the same open port, so it
works while the reader keeps reporting tags.
"""

import asyncio
import logging
import threading
import time

import config
from core import tzbot_writer as tw
from drivers.rfid_tzbot import TzbotRFIDReader, tag_string

logger = logging.getLogger(__name__)

HEAD = bytes([0xAA, 0x53, 0x29, 0x01])
FRAME_LEN = 16
SILENT_S = 2.0              # no valid frame for this long: reopen and search the baud again

_active = None              # the running TzbotSerialReader (for the RFID page's WRITE TAG)


# ── frame helpers (pure, tested) ─────────────────────────────────────────────

def parse_broadcast(buf: bytearray):
    """Take every complete broadcast frame out of buf (in place).
    Returns [(state, strength, tag_id, raw16), ...]."""
    out = []
    while True:
        i = buf.find(HEAD)
        if i < 0:
            del buf[:max(0, len(buf) - (len(HEAD) - 1))]
            return out
        if i:
            del buf[:i]
        if len(buf) < FRAME_LEN:
            return out
        if buf[FRAME_LEN - 1] != 0xAE:
            del buf[:1]                     # false header
            continue
        f = bytes(buf[:FRAME_LEN])
        del buf[:FRAME_LEN]
        out.append((f[5], f[6], int.from_bytes(f[7:11], "big"), f))


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def modbus_request(addr: int, start: int = 1000, count: int = 11) -> bytes:
    body = bytes([addr & 0xFF, 0x04, start >> 8, start & 0xFF, count >> 8, count & 0xFF])
    c = crc16_modbus(body)
    return body + bytes([c & 0xFF, c >> 8])


def parse_modbus(buf: bytearray, addr: int, count: int = 11):
    """One response to modbus_request() out of buf, or None if not complete.
    Returns (state, strength, tag_id, raw) and removes it from buf."""
    n = 5 + 2 * count
    while len(buf) >= n:
        if buf[0] != addr or buf[1] != 0x04 or buf[2] != 2 * count:
            del buf[:1]
            continue
        f = bytes(buf[:n])
        if crc16_modbus(f[:-2]) != (f[-2] | (f[-1] << 8)):
            del buf[:1]
            continue
        del buf[:n]
        regs = [int.from_bytes(f[3 + 2 * k:5 + 2 * k], "big") for k in range(count)]
        tag_id = int.from_bytes(bytes(r & 0xFF for r in regs[3:7]), "big")
        return regs[1] & 0xFF, regs[2] & 0xFF, tag_id, f
    return None


# ── driver ───────────────────────────────────────────────────────────────────

class TzbotSerialReader(TzbotRFIDReader):

    def __init__(self, serial_factory=None):
        super().__init__()
        self._name = "RFID TZBOT (RS485)"
        # serial_factory(port, baud) -> object with read / write / close (tests)
        self._factory = serial_factory
        self._stop = threading.Event()
        self._write_req = None          # {"id", "event", "result" | "error"}
        self._write_lock = threading.Lock()
        self.port = None
        self.baud = None
        self.mode = config.RFID_TZBOT_RS485_MODE
        self.addr = config.RFID_TZBOT_RS485_ADDR
        self.active = True          # False = frames are not used ("auto" while on CAN)
        self.fail_count = 0         # RS485 attempts failed in a row (0 = working / not tried yet)

    # -- serial thread --------------------------------------------------------
    def _open(self, port, baud):
        if self._factory is not None:
            return self._factory(port, baud)
        import serial
        return serial.serial_for_url(port, baud, timeout=0.01)

    def _bauds(self):
        order = []
        for b in (tw._answered_baud.get(self.port), config.RFID_TZBOT_SERIAL_BAUD) + tw.BAUDS:
            if b and b not in order:
                order.append(b)
        return order

    def _probe(self, ser):
        """True if valid frames arrive at this baud within ~0.5 s (broadcast
        sends every 10 ms, so 0.5 s is ~50 frames)."""
        buf = bytearray()
        t_end = time.monotonic() + (0.5 if self.mode == "broadcast" else 0.6)
        while time.monotonic() < t_end and not self._stop.is_set():
            if self.mode == "poll":
                ser.write(modbus_request(self.addr))
                t_r = time.monotonic() + 0.15
                while time.monotonic() < t_r:
                    buf += ser.read(64)
                    if parse_modbus(buf, self.addr) is not None:
                        return True
            else:
                buf += ser.read(64)
                if parse_broadcast(buf):
                    return True
        return False

    def _thread(self, loop, aq):
        warned = False
        while not self._stop.is_set():
            port = tw.find_port(config.RFID_TZBOT_SERIAL_PORT)
            if not port:
                if not warned:
                    logger.error("[TZBOT] no USB-RS485 adapter found (rfid.TZBOT_SERIAL_PORT %r) - plug it in; "
                                 "on Ubuntu a CH340 needs 'sudo apt remove brltty'", config.RFID_TZBOT_SERIAL_PORT)
                    warned = True
                self.fail_count += 1
                self._stop.wait(1.0)
                continue
            self.port = port
            ser = None
            for b in self._bauds():
                if self._stop.is_set():
                    break
                try:
                    ser = self._open(port, b)
                except Exception as e:
                    if not warned:
                        logger.error("[TZBOT] cannot open %s: %s", port, e)
                        warned = True
                    ser = None
                    break
                if self._probe(ser):
                    self.baud = b
                    tw._answered_baud[port] = b
                    break
                ser.close()
                ser = None
            if ser is None:
                if not warned:
                    logger.error("[TZBOT] no frames from the reader on %s at %s baud - set the reader to RS485 Mode, "
                                 "Broadcast (TZBOT RFID Tool), check A/B and GND", port,
                                 " / ".join(map(str, self._bauds())))
                    warned = True
                self.baud = None
                self.fail_count += 1
                self._stop.wait(1.0)
                continue
            warned = False
            self.fail_count = 0
            logger.info("[TZBOT] reader found on %s at %d baud (RS485 %s)", port, self.baud, self.mode)
            try:
                self._serve(ser, loop, aq)
            except Exception as e:
                logger.warning("[TZBOT] serial link lost on %s: %s", port, e)
                self.fail_count += 1
            finally:
                try:
                    ser.close()
                except Exception:
                    pass
                self.baud = None

    def _serve(self, ser, loop, aq):
        buf = bytearray()
        last_ok = time.monotonic()
        next_poll = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if self._write_req is not None:
                self._do_write(ser, buf, loop, aq)
                last_ok = time.monotonic()
                continue
            if self.mode == "poll" and now >= next_poll:
                ser.write(modbus_request(self.addr))
                next_poll = now + config.RFID_TZBOT_POLL_S
            buf += ser.read(64)
            frames = parse_broadcast(buf) if self.mode == "broadcast" else []
            if self.mode == "poll":
                r = parse_modbus(buf, self.addr)
                if r is not None:
                    frames = [r]
                if len(buf) > 256:
                    del buf[:-64]
            for st, strength, tag_id, raw in frames:
                last_ok = time.monotonic()
                loop.call_soon_threadsafe(aq.put_nowait, (last_ok, st, strength, tag_id, raw))
            if time.monotonic() - last_ok > SILENT_S:
                raise IOError(f"no valid frame for {SILENT_S:.0f} s")

    def _do_write(self, ser, buf, loop, aq):
        """Set ID over the open port, frames keep flowing meanwhile."""
        req = self._write_req
        frame = tw.set_id_frame(req["id"])
        t0 = time.monotonic()
        tries = 0
        tail = bytearray()
        try:
            while time.monotonic() - t0 < req.get("timeout", 3.0):
                ser.write(frame)
                tries += 1
                t_step = time.monotonic() + 0.1
                while time.monotonic() < t_step:
                    chunk = ser.read(64)
                    if not chunk:
                        continue
                    tail += chunk
                    if tw.ACK in tail:
                        req["result"] = {"ok": True, "tries": tries, "ms": round((time.monotonic() - t0) * 1000),
                                         "baud": self.baud, "port": self.port}
                        buf.clear()
                        return
                    del tail[:-16]
                    if self.mode == "broadcast":
                        buf += chunk
                        for st, strength, tag_id, raw in parse_broadcast(buf):
                            loop.call_soon_threadsafe(aq.put_nowait, (time.monotonic(), st, strength, tag_id, raw))
            req["error"] = (f"no answer to Set ID from the reader on {self.port} at {self.baud} baud "
                            f"({tries} tries) - tag held under the reader?")
        finally:
            self._write_req = None
            req["event"].set()

    def write_id(self, tag_id: int, timeout: float = 3.0) -> dict:
        """Called from the Flask thread (RFID page WRITE TAG)."""
        if self.baud is None:
            raise tw.WriteError("the RS485 reader is not connected (no frames) - see the RFID page / log")
        if not self._write_lock.acquire(blocking=False):
            raise tw.WriteError("a write is already running")
        try:
            tw.set_id_frame(tag_id)              # range check
            req = {"id": tag_id, "timeout": timeout, "event": threading.Event()}
            self._write_req = req
            if not req["event"].wait(timeout + 2.0):
                self._write_req = None
                raise tw.WriteError("RS485 reader thread did not answer")
            if "error" in req:
                raise tw.WriteError(req["error"])
            return req["result"]
        finally:
            self._write_lock.release()

    # -- asyncio side -----------------------------------------------------------
    async def run(self, state):
        global _active
        _active = self
        loop = asyncio.get_running_loop()
        aq = asyncio.Queue()
        self._stop.clear()
        th = threading.Thread(target=self._thread, args=(loop, aq), name="tzbot-rs485", daemon=True)
        th.start()
        mon = state.rfid_monitor
        linked = False
        last_emit = {}
        logger.info("[TZBOT] reading the reader over RS485 (%s, adapter %s)", self.mode, config.RFID_TZBOT_SERIAL_PORT)
        seen = None                 # (state, tag there, id) of the last frame, for the change log
        n_changes = 0
        try:
            while True:
                try:
                    t, st, strength, tag_id, raw = await asyncio.wait_for(aq.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    if linked and not self.active:
                        linked = False
                    elif linked:
                        linked = False
                        logger.warning("[TZBOT] no frame from the reader for 1 s")
                        if mon is not None:
                            mon.link_down(time.monotonic(), "no TZBOT RS485 frame for 1 s (adapter, A/B, power, "
                                                            "RS485 Mode + Broadcast in the TZBOT tool?)")
                    self._flush_pass()
                    continue
                now = time.monotonic()
                if not self.active:
                    linked = False
                    continue
                if not linked:
                    linked = True
                    if mon is not None:
                        mon.link_up(now, "RS485 %s @ %s baud" % (self.port, self.baud))
                self._record_rx()
                present = strength > 0      # not STATE: see the module docstring
                key = (st, present, tag_id)
                if key != seen:
                    seen = key
                    n_changes += 1
                    # First changes at INFO so the real frame layout is in the log.
                    (logger.info if n_changes <= 30 else logger.debug)(
                        "[TZBOT] frame: state %d strength %d id %08X -> %s  (%s)", st, strength, tag_id,
                        "TAG %s" % tag_string(tag_id) if present else "no tag", raw.hex(" ").upper())
                self.last_id = tag_id
                state.tzbot_live = {"id": tag_id, "strength": strength if present else 0, "fresh": True,
                                    "count": None, "t": time.time()}
                if not present:
                    if mon is not None:
                        mon.on_raw(now, raw, "no tag (last ID %s)" % tag_string(tag_id))
                    if self._pass is not None and now - self._pass[3] > 0.3:
                        self._flush_pass()
                    continue
                tag = tag_string(tag_id)
                if mon is not None:
                    from core.rfid_monitor import context as _ctx
                    mon.on_read(now, tag, "%08X" % tag_id, strength, 1, 0, _ctx(state),
                                frame=raw, note=f"tag {tag} strength {strength}")
                if now - last_emit.get(tag, -1e9) >= config.RFID_TZBOT_EMIT_S:
                    last_emit[tag] = now
                    state.rfid_queue.put_nowait(tag)
                self._count_pass(tag, strength, now)
        finally:
            self._stop.set()
            if _active is self:
                _active = None


def active():
    return _active


# ── "auto": RS485 first, CAN as the fallback ─────────────────────────────────

from drivers.base import SensorDriver  # noqa: E402


class TzbotAutoReader(SensorDriver):
    """rfid.TZBOT_INTERFACE "auto": read the TZBOT over RS485; when RS485 fails
    TZBOT_RS485_TRIES times in a row (no adapter, no frames at any baud, or the
    link is lost), use the reader's CAN frames instead. RS485 has priority: it
    keeps being retried in the background and is used again as soon as it
    works. Both readers run all the time; only the active one feeds the AGV
    (tags, RFID page, watchdog).

    The reader sends its tag data on ONE interface (RS485 Mode or CAN Mode in
    the TZBOT RFID Tool), so CAN only takes over when the reader is set to CAN,
    or the RS485 wiring / adapter is gone and the reader is set to CAN."""

    def __init__(self):
        super().__init__("RFID TZBOT (RS485, CAN fallback)")
        self.rs = TzbotSerialReader()
        self.can = TzbotRFIDReader()
        self.iface = "rs485"
        self.rs.active, self.can.active = True, False
        self.switches = 0

    def _pick(self):
        return "can" if self.rs.fail_count >= config.RFID_TZBOT_RS485_TRIES else "rs485"

    def get_health(self):
        h = (self.rs if self.iface == "rs485" else self.can).get_health()
        h["detail"] = f"{self._name}: on {self.iface.upper()}"
        return h

    async def run(self, state):
        tasks = [asyncio.create_task(self.rs.run(state)), asyncio.create_task(self.can.run(state))]
        state.tzbot_iface = self.iface
        mon = state.rfid_monitor
        try:
            while True:
                await asyncio.sleep(0.2)
                for t in tasks:
                    if t.done() and not t.cancelled() and t.exception() is not None:
                        raise t.exception()
                want = self._pick()
                if want == self.iface:
                    continue
                self.switches += 1
                if want == "can":
                    logger.warning("[TZBOT] RS485 failed %d times in a row - using CAN (node %d) until RS485 "
                                   "works again", self.rs.fail_count, config.RFID_TZBOT_NODE)
                else:
                    logger.warning("[TZBOT] RS485 works again (%s @ %s) - back from CAN to RS485",
                                   self.rs.port, self.rs.baud)
                self.rs.active, self.can.active = want == "rs485", want == "can"
                self.iface = state.tzbot_iface = want
                if mon is not None:
                    mon.link_down(time.monotonic(), f"switching TZBOT link to {want.upper()}")
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
