"""Serial link to the reader: a background thread reads and decodes frames;
commands are resent every 100 ms until their answer arrives (like the
Windows tool), with a timeout so a wrong port/baud does not hang."""
from __future__ import annotations

import glob
import re
import threading
import time
from collections import deque

from . import protocol as P

try:
    import serial                                    # bundled pyserial (vendor/)
    from serial.tools import list_ports
except Exception:                                    # pragma: no cover
    serial = None
    list_ports = None

RESEND_S = 0.1
TIMEOUT_S = 3.0
VERIFY_S = 1.5        # after Set ID: wait this long for the new ID in the live frames
CONFIRM_S = 60        # ... then keep watching this long (the reader re-reads a tag's ID
                      # only when the tag comes into the field again)


class ReaderError(RuntimeError):
    pass


class Reader:
    def __init__(self) -> None:
        self.ser = None
        self.port = None
        self.baud = 9600
        self.lock = threading.RLock()
        self.params = None
        self.tag = None
        self.tag_time = 0.0
        self.frames = 0
        self.log = deque(maxlen=200)
        self.busy = None                              # "load" | "save" | "setid"
        self._parser = P.Parser()
        self._thread = None
        self._stop = threading.Event()
        self._acks = 0
        self._verify = None     # (id, deadline): written ID not yet seen on a tag
        self._tag_times = deque(maxlen=2000)   # arrival times of tag frames (frames/s)
        self._rate_check_t = 0
        self._params_seq = 0

    # ---------------------------------------------------------------- utils
    def note(self, msg: str, level: str = "info") -> None:
        self.log.append({"t": time.strftime("%H:%M:%S"), "msg": msg, "level": level})

    @staticmethod
    def list_ports():
        ports = []
        try:
            if list_ports is not None:
                ports = [(p.device, p.description or "", p.hwid or "") for p in list_ports.comports()]
        except Exception:
            ports = []
        if not ports:
            ports = [(d, "", "") for d in sorted(glob.glob("/dev/cu.*") + glob.glob("/dev/ttyUSB*")
                                                  + glob.glob("/dev/ttyACM*"))]
        devs = {d for d, _, _ in ports}
        out = []
        for dev, desc, hwid in ports:
            if dev.startswith("/dev/tty.") and dev.replace("/dev/tty.", "/dev/cu.") in devs:
                continue                              # macOS: use cu.*, tty.* waits for carrier
            if any(k in dev for k in ("Bluetooth-Incoming-Port", "debug-console", "wlan-debug")):
                continue
            out.append({"device": dev, "description": desc})
        out.sort(key=lambda d: (0 if "usb" in (d["device"] + d["description"]).lower() else 1,
                                re.sub(r"\d+", lambda m: m.group().zfill(4), d["device"])))   # COM3 before COM10
        return out

    # ------------------------------------------------------------ transport
    @property
    def connected(self) -> bool:
        return self.ser is not None

    def connect(self, port: str, baud: int) -> None:
        if serial is None:
            raise ReaderError("pyserial is missing")
        self.disconnect(quiet=True)
        try:
            # serial_for_url also accepts "socket://127.0.0.1:7777" (Reader Simulator on Windows)
            self.ser = serial.serial_for_url(port, int(baud), bytesize=8, parity="N", stopbits=1, timeout=0.05)
        except Exception as e:
            self.ser = None
            raise ReaderError("Could not open %s: %s" % (port, e))
        self.port, self.baud = port, int(baud)
        self.params, self.tag, self.frames = None, None, 0
        self._parser = P.Parser()
        self._stop.clear()
        self._thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._thread.start()
        self.note("Connected to %s at %d baud" % (port, int(baud)))
        self._rate_check_t = time.time() + 4.0

    def disconnect(self, quiet: bool = False) -> None:
        self._stop.set()
        s, self.ser = self.ser, None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
            if not quiet:
                self.note("Disconnected")
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None

    def _rx_loop(self) -> None:
        while not self._stop.is_set():
            s = self.ser
            if s is None:
                return
            try:
                data = s.read(s.in_waiting or 1)       # whatever has arrived, no waiting for 256 bytes
            except Exception as e:
                self.note("Serial error: %s" % e, "error")
                self.ser = None
                return
            if not data:
                continue
            for kind, fr in self._parser.feed(data):
                if kind == "tag":
                    self._tag_times.append(time.time())
                self.frames += 1
                if kind == "tag":
                    self.tag = P.parse_tag(fr)
                    self.tag_time = time.time()
                    v = self._verify
                    if v is not None:
                        if self.tag["detected"] and self.tag["id"] == v[0]:
                            self.note("Write confirmed: the tag now reads ID %d (0x%X), AGV tag %04X"
                                      % (v[0], v[0], v[0] & 0xFFFF))
                            self._verify = None
                        elif time.time() > v[1]:
                            self.note("ID %d not seen on a tag within %d s - lift the tag away and put it back "
                                      "to check it" % (v[0], CONFIRM_S), "warn")
                            self._verify = None
                elif kind == "params":
                    self.params = P.parse_params(fr)
                    self._params_seq += 1
                elif kind == "ack":
                    self._acks += 1

    def _write(self, data: bytes) -> None:
        s = self.ser
        if s is None:
            raise ReaderError("Not connected")
        try:
            s.write(data)
        except Exception as e:
            raise ReaderError("Write failed: %s" % e)

    def _until(self, frame: bytes, done, what: str) -> None:
        t_end = time.time() + TIMEOUT_S
        while time.time() < t_end:
            self._write(frame)
            t_step = time.time() + RESEND_S
            while time.time() < t_step:
                if done():
                    return
                time.sleep(0.01)
        raise ReaderError("No answer to %s - check port, baud rate and wiring (RS232: TX/RX crossed)" % what)

    # ------------------------------------------------------------- commands
    def load(self) -> dict:
        with self.lock:
            self.busy = "load"
            try:
                seq = self._params_seq
                self._until(P.CMD_READ, lambda: self._params_seq != seq, "Load")
                self.note("Parameters loaded")
                return self.params
            finally:
                self.busy = None

    def save(self, p: dict) -> None:
        self._check(p)
        with self.lock:
            self.busy = "save"
            try:
                acks = self._acks
                self._until(P.cmd_save(p), lambda: self._acks != acks, "Save")
                self.note("Parameters saved: %s, CAN node %d @ %s, RS485 node %d @ %d, %s, cycle %d ms" % (
                    P.INTERFACES[p["interface"]], p["can_id"], P.CAN_RATES[p["can_baud"]], p["rs485_id"],
                    P.BAUD_RATES[p["rs485_baud"]], P.WORK_MODES[p["work_mode"]], P.CYCLES_MS[p["cycle"]]))
            finally:
                self.busy = None
        try:
            self.load()                                  # read back, like the tool's Load after Save
        except ReaderError:
            pass

    def set_id(self, tag_id: int) -> dict:
        """Write the ID like RFIDToolCom does: sent even if the reader reports
        no tag (state 1). Then watch the live frames for up to VERIFY_S: the
        write is verified when the reader shows a detected tag with the new ID."""
        if not 0 <= int(tag_id) < 2 ** 64:
            raise ReaderError("ID must be 0 ... 2^64-1")
        recent = self.tag is not None and time.time() - self.tag_time < 1.0
        if recent and not self.tag.get("detected"):
            self.note("The reader reports no tag (state %d, DET off) - sending anyway, as RFIDToolCom does" % self.tag["state"], "warn")
        with self.lock:
            self.busy = "setid"
            try:
                acks = self._acks
                self._until(P.cmd_set_id(tag_id), lambda: self._acks != acks, "Set ID")
                want = tag_id & 0xFFFFFFFF
                t_end = time.time() + VERIFY_S
                while time.time() < t_end:
                    t = self.tag
                    if t and t.get("detected") and t["id"] == want and time.time() - self.tag_time < 0.5:
                        self.note("Tag ID %d (0x%X) written and read back" % (tag_id, tag_id))
                        return {"verified": True}
                    time.sleep(0.05)
                t = self.tag
                if t and t.get("detected"):
                    # Normal: the reader keeps showing the ID it read when the
                    # tag arrived; the new one appears once the tag is re-read.
                    self.note("ID %d written (reader acknowledged). The reader still shows the old ID %d - lift the "
                              "tag away and put it back to see the new one" % (tag_id, t["id"]))
                    self._verify = (want, time.time() + CONFIRM_S)
                    return {"verified": False, "pending": True, "seen": "tag %d" % t["id"]}
                self.note("ID %d sent, but no tag is under the reader - nothing was written. Put the tag under "
                          "the reader (DET light on) and write again" % tag_id, "warn")
                return {"verified": False, "pending": False, "seen": "no tag"}
            finally:
                self.busy = None

    @staticmethod
    def _check(p: dict) -> None:
        rng = {"interface": 2, "rs485_baud": 3, "rs232_baud": 3, "can_baud": 3, "work_mode": 2, "cycle": 4,
               "rs485_id": 255, "can_id": 65535}
        for k, hi in rng.items():
            if k not in p or not 0 <= int(p[k]) <= hi:
                raise ReaderError("%s must be 0 ... %d" % (k, hi))
        if p["interface"] == 1 and p["work_mode"] == 0 and p["cycle"] == 0 and p["rs485_baud"] < 2:
            raise ReaderError("RS485 broadcast every 4 ms needs 38400 baud or more - choose a 10 ms cycle")

    def state(self) -> dict:
        tag = None
        if self.tag is not None:
            tag = dict(self.tag)
            tag["age"] = round(time.time() - self.tag_time, 2)
            tag["live"] = tag["age"] < 1.0
            now = time.time()
            recent = [x for x in list(self._tag_times) if x >= now - 2.0]
            tag["rate"] = round(len(recent) / 2.0, 1)          # tag frames per second (last 2 s)
            if self._rate_check_t and now > self._rate_check_t:
                self._rate_check_t = 0
                p = self.params or {}
                if tag["rate"] < 20:
                    self.note("The reader sends only %.0f frames/s on this port, so the page lags behind the DET "
                              "light. Broadcast every 4/10 ms gives 250/100 frames/s - check work mode and cycle "
                              "(now: %s, %s ms) and interface (now: %s): with interface CAN the reader may send "
                              "only slowly on RS232/RS485." % (
                                  tag["rate"], P.WORK_MODES[p["work_mode"]] if "work_mode" in p else "?",
                                  P.CYCLES_MS[p["cycle"]] if "cycle" in p else "?",
                                  P.INTERFACES[p["interface"]] if "interface" in p else "?"), "warn")
        return {"connected": self.connected, "port": self.port, "baud": self.baud, "params": self.params,
                "tag": tag, "frames": self.frames, "busy": self.busy, "log": list(self.log)[-60:]}
