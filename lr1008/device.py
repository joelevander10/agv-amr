"""Serial session with an LR-1008 - port of MainWindow.RadarInit / receive
loop / SaveData / WinAbout / WinImpExp for the F31 model."""

from __future__ import annotations

import queue
import struct
import threading
import time
import traceback
from typing import Callable, Dict, List, Optional

from . import protocol as P
from . import inifile

try:
    import serial  # type: ignore
    from serial.tools import list_ports  # type: ignore
except Exception:  # pragma: no cover - reported to the user at runtime
    serial = None
    list_ports = None


class CommandError(RuntimeError):
    pass


class Lidar:
    """One connection. All public methods are thread-safe."""

    BAUDS = [9600, 19200, 38400, 115200, 576000]

    def __init__(self, publish: Callable[[str, dict], None]):
        self.publish = publish
        self.ser = None
        self.reader: Optional[threading.Thread] = None
        self.alive = False
        self.parser = P.FrameParser()
        self.cmd_lock = threading.RLock()
        self.wait_lock = threading.Lock()
        self.waiters: Dict[bytes, List[dict]] = {}
        self.busy = ""
        self.port = ""
        self.baud = 0
        self.protocol = "serial"
        self._reset_state()

    # ------------------------------------------------------------------ state
    def _reset_state(self):
        self.ready = False
        self.version_text = ""
        self.serial_no = ""
        self.version = 0
        self.function_model = -1
        self.scan_area = (-45, 225)
        self.max_distance = P.MAX_DISTANCE_CM
        self.trigger_mode = "io"
        self.areas: List[P.Area] = [P.Area(c) for c in range(P.AREAS)]
        self.areas_loaded = False
        self.monitoring = False
        self.work_area = -1
        self.error_code = 0
        self._err_count = 0
        self.inputs = [False] * 4
        self.outputs = [False] * 3
        self.trigger = None
        self._last_scan_pub = 0.0
        self._last_status_pub = 0.0
        self.frames_rx = 0
        self.scans_rx = 0

    def snapshot(self) -> dict:
        return {
            "connected": self.ser is not None,
            "port": self.port, "baud": self.baud, "protocol": self.protocol,
            "ready": self.ready, "busy": self.busy,
            "version": self.version_text, "serial_no": self.serial_no, "version_date": self.version,
            "function_model": self.function_model,
            "scan_area": list(self.scan_area), "max_distance": self.max_distance,
            "trigger_mode": self.trigger_mode,
            "monitoring": self.monitoring,
            "work_area": self.work_area,
            "error_code": self.error_code if self._err_count >= 10 or self.error_code == 0 else 0,
            "error_text": P.ERROR_CODES.get(self.error_code, "Unknown error") if self._err_count >= 10 else "",
            "inputs": self.inputs, "outputs": self.outputs,
            "areas_loaded": self.areas_loaded,
            "frames_rx": self.frames_rx, "scans_rx": self.scans_rx,
        }

    def log(self, msg: str, level: str = "info"):
        self.publish("log", {"t": time.strftime("%H:%M:%S"), "level": level, "msg": msg})

    def _state_changed(self):
        self.publish("state", self.snapshot())

    # ------------------------------------------------------------- transport
    @staticmethod
    def list_ports() -> List[dict]:
        ports = []
        try:
            if list_ports is not None:
                ports = [(p.device, p.description or "", p.hwid or "") for p in list_ports.comports()]
        except Exception:
            ports = []
        if not ports:  # fallback: plain device scan
            import glob
            ports = [(d, "", "") for d in sorted(glob.glob("/dev/cu.*") + glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))]
        devs = {d for d, _, _ in ports}
        out = []
        for dev, desc, hwid in ports:
            # on macOS use the call-out device (cu.*); tty.* blocks waiting for carrier
            if dev.startswith("/dev/tty.") and dev.replace("/dev/tty.", "/dev/cu.") in devs:
                continue
            if any(k in dev for k in ("Bluetooth-Incoming-Port", "debug-console", "wlan-debug")):
                continue
            out.append({"device": dev, "description": desc, "hwid": hwid})
        out.sort(key=lambda d: (0 if ("usb" in d["device"].lower() or "usb" in d["hwid"].lower()) else 1, d["device"]))
        return out

    def connect(self, port: str, baud: int, protocol: str = "serial"):
        if serial is None:
            raise CommandError("pyserial is not available")
        self.disconnect(quiet=True)
        self._reset_state()
        self.port, self.baud, self.protocol = port, int(baud), protocol
        try:
            # UartComOpen: 8 data bits, no parity, 1 stop bit
            self.ser = serial.Serial(port, int(baud), bytesize=8, parity="N", stopbits=1, timeout=0.05)
        except Exception as e:
            self.ser = None
            raise CommandError("Serial connection failed: %s" % e)
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass
        self.alive = True
        self.reader = threading.Thread(target=self._read_loop, name="lidar-rx", daemon=True)
        self.reader.start()
        self.log("Serial connection successful (%s @ %d)" % (port, baud))
        self._state_changed()
        threading.Thread(target=self._init_thread, name="lidar-init", daemon=True).start()

    def disconnect(self, quiet: bool = False):
        if self.ser is not None:
            try:
                # SerialPortClose(): re-lock parameters before closing
                self.ser.write(P.cmd_lock(True))
                time.sleep(0.05)
            except Exception:
                pass
        self.alive = False
        s, self.ser = self.ser, None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
        with self.wait_lock:
            for lst in self.waiters.values():
                for w in lst:
                    w["ev"].set()
            self.waiters.clear()
        if not quiet:
            self.log("Serial port closed")
        self.ready = False
        self._state_changed()

    def _read_loop(self):
        s = self.ser
        while self.alive and s is not None:
            try:
                data = s.read(4096)
            except Exception as e:
                if self.alive:
                    self.log("Serial read error: %s" % e, "error")
                    threading.Thread(target=self.disconnect, daemon=True).start()
                return
            if not data:
                continue
            for fr in self.parser.feed(data):
                self.frames_rx += 1
                try:
                    self._dispatch(fr)
                except Exception:
                    self.log("Frame handling error: " + traceback.format_exc().splitlines()[-1], "warn")

    def send_raw(self, data: bytes):
        s = self.ser
        if s is None:
            raise CommandError("not connected")
        s.write(data)

    def transact(self, frame: bytes, timeout: float = 2.5, attempts: int = 4, check_status: bool = True) -> bytes:
        """Common.CommandSendDataToLiar: send, wait for the reply, retry up
        to 4 times. A negative status counts as a failed attempt, exactly
        like the original."""
        rcmd = P.response_cmd(frame[4:6])
        with self.cmd_lock:
            last_nak = None
            for _ in range(attempts):
                if self.ser is None:
                    raise CommandError("not connected")
                w = {"ev": threading.Event(), "frame": None}
                with self.wait_lock:
                    self.waiters.setdefault(rcmd, []).append(w)
                try:
                    self.send_raw(frame)
                    w["ev"].wait(timeout)
                finally:
                    with self.wait_lock:
                        lst = self.waiters.get(rcmd, [])
                        if w in lst:
                            lst.remove(w)
                fr = w["frame"]
                if fr is None:
                    continue
                if check_status and not P.reply_ok(fr):
                    last_nak = fr
                    time.sleep(0.2)
                    continue
                return fr
            if last_nak is not None:
                raise CommandError("device rejected command %s (status %d)" % (frame[4:6].hex().upper(), last_nak[10]))
            raise CommandError("no reply to command %s" % frame[4:6].hex().upper())

    # ---------------------------------------------------------------- receive
    def _dispatch(self, fr: bytes):
        cmd = fr[4:6]
        with self.wait_lock:
            lst = self.waiters.get(cmd)
            if lst:
                for w in lst:
                    w["frame"] = fr
                    w["ev"].set()
                lst.clear()
        c = cmd.hex().upper()
        if c == "D508":
            if self.ready:
                self._handle_status(P.parse_status_d5_08(fr, 10, False, self.version))
        elif c == "D50B":
            if self.version:
                scan, idx = P.parse_scan_d5_0b(fr)
                self._handle_scan(scan)
                if self.ready:
                    self._handle_status(P.parse_status_d5_08(fr, idx, True, self.version))
        elif c in ("D501", "D503"):
            if self.version:
                self._handle_scan(P.parse_scan_d5_01(fr) if c == "D501" else P.parse_scan_d5_03(fr))
        elif c == "D50E":
            self.trigger = P.parse_trigger_d5_0e(fr)
            self.publish("trigger", self.trigger)
        elif c == "F30B":
            pass  # handled by waiter
        elif c == "F401" and not self.busy:
            pass

    def _handle_scan(self, scan: dict):
        self.scans_rx += 1
        now = time.time()
        if now - self._last_scan_pub < 0.06:
            return
        self._last_scan_pub = now
        self.publish("scan", scan)

    def _handle_status(self, st: dict):
        changed = False
        if st["work_area"] != self.work_area:
            self.work_area = st["work_area"]
            changed = True
        if st["error"]:
            self._err_count += 1
            if self._err_count == 10:
                self.log("Device reports error E%d: %s" % (st["error"], P.ERROR_CODES.get(st["error"], "unknown")), "error")
                changed = True
        else:
            if self._err_count >= 10:
                changed = True
            self._err_count = 0
        self.error_code = st["error"]
        if st["inputs"] != self.inputs or st["outputs"] != self.outputs:
            self.inputs, self.outputs = st["inputs"], st["outputs"]
            changed = True
        now = time.time()
        if changed or now - self._last_status_pub > 1.0:
            self._last_status_pub = now
            self.publish("status", {"work_area": self.work_area, "inputs": self.inputs, "outputs": self.outputs,
                                    "error_code": self.error_code if self._err_count >= 10 else 0,
                                    "error_text": P.ERROR_CODES.get(self.error_code, "Unknown error") if self._err_count >= 10 else "",
                                    "monitoring": self.monitoring})

    # ---------------------------------------------------------------- init
    def _init_thread(self):
        self.busy = "Initialising"
        self._state_changed()
        try:
            self._radar_init()
        except CommandError as e:
            self.log("Initialisation stopped: %s" % e, "error")
        except Exception as e:
            self.log("Initialisation error: %s" % e, "error")
        finally:
            self.busy = ""
            self._state_changed()

    def _radar_init(self):
        """MainWindow.RadarInit for RadraType.F31 over the serial/Type-C link."""
        self.log("The device is initializing. Please wait...")
        mode = 3 if self.protocol == "typec" else 1
        try:
            fr = self.transact(P.cmd_get_version())
        except CommandError:
            raise CommandError("failed to get software version - check the port, baud rate and wiring")
        self.version_text, self.serial_no, self.version = P.parse_version(fr)
        self.trigger_mode = "protocol" if "II" in self.version_text else "io"
        self.log("Firmware: %s" % self.version_text)
        self.log("Serial number: %s" % self.serial_no)
        self.log("Switch area group: %s" % ("protocol mode" if self.trigger_mode == "protocol" else "I/O mode"))
        self._state_changed()
        if P.model_code(self.version_text) != "F31":
            raise CommandError("the connected radar (%s) is not an LR-1008 (F31)" % (P.model_code(self.version_text) or "unknown model"))
        self.send_raw(P.cmd_monitor(False))  # stop monitoring
        time.sleep(0.05)
        self.transact(P.cmd_lock(False))
        fr = self.transact(P.cmd_get_function_model())
        self.function_model = fr[10]
        self.log({0: "Navigation mode", 1: "Obstacle avoidance mode"}.get(self.function_model, "Navigation & obstacle avoidance mode"))
        if self.function_model == 3:
            raise CommandError("abnormal functional mode")
        fr = self.transact(P.cmd_get_scan_area())
        self.scan_area = (P.trunc_div(P.be16(fr, 10), 100), P.trunc_div(P.be16(fr, 12), 100))
        self.log("Scanned area: %d deg - %d deg" % self.scan_area)
        self.transact(P.cmd_get_max_distance())
        self.max_distance = P.MAX_DISTANCE_CM
        self.log("Radar range: %d cm" % self.max_distance)
        self.transact(P.cmd_report_channel(mode))
        self.log("Type-C communication mode" if mode == 3 else "Serial communication mode")
        self.transact(P.cmd_lock(True))
        if self.function_model in (1, 2):
            self._load_areas()
        if self.function_model != 0:
            self.transact(P.cmd_monitor(True))
            self.monitoring = True
        self.ready = True
        self.log("Loading finished")
        self._state_changed()

    def _load_areas(self):
        try:
            fr = self.transact(P.cmd_export_config(), timeout=3.0)
            exp = P.parse_export_f4_0b(fr)
            self.areas = sorted(exp.areas, key=lambda a: a.code)
            self.export_cache = exp
        except (CommandError, ValueError, IndexError):
            self.log("Loading areas data...")
            areas = []
            for code in range(P.AREAS):
                fr = self.transact(P.cmd_get_area(code))
                areas.append(P.parse_area_f4_01(fr, self.version))
            self.areas = sorted(areas, key=lambda a: a.code)
        self.areas_loaded = True
        self.publish("areas", {"areas": [a.to_json() for a in self.areas]})

    # ------------------------------------------------------------- guarded op
    def _op(self, name: str):
        if self.ser is None:
            raise CommandError("not connected")
        if not self.ready:
            raise CommandError("device is not initialised yet")
        if self.busy:
            raise CommandError("busy: %s" % self.busy)
        self.busy = name
        self._state_changed()

    def _op_done(self):
        self.busy = ""
        self._state_changed()

    # ---------------------------------------------------------- monitoring
    def set_monitoring(self, on: bool):
        if self.ser is None:
            raise CommandError("not connected")
        self.send_raw(P.cmd_monitor(on))  # Rb_Start_Click / Rb_Pause_Click (serial: raw send)
        self.monitoring = on
        self._state_changed()

    # --------------------------------------------------------------- areas
    def reload_areas(self):
        self._op("Reading areas")
        try:
            self._load_areas()
            self.log("Areas reloaded from the lidar")
        finally:
            self._op_done()

    def save_areas(self, items: List[dict]) -> List[dict]:
        """MainWindow.SaveData. items: [{code, shape, points}] with
        device-frame points in stored order. Returns per-item results."""
        payloads = []
        for it in items:
            code = int(it["code"])
            shape = int(it["shape"])
            pts = [(int(p[0]), int(p[1])) for p in it["points"]]
            if shape == P.SHAPE_POLYGON:
                pts = P.sort_polygon(pts)
            try:
                payloads.append((code, shape, pts, P.encode_area(code, shape, pts)))
            except P.AreaError as e:
                raise CommandError("Group %d %s layer: %s" % (code // 3 + 1, P.LAYER_NAMES[code % 3], e))
        self._op("Saving areas")
        results = []
        try:
            try:
                self.transact(P.cmd_monitor(False))  # StopRadarData
            except CommandError as e:
                raise CommandError("failed to stop monitoring: %s" % e)
            self.monitoring = False
            for code, shape, pts, payload in payloads:
                label = "Area group %d %s layer" % (code // 3 + 1, P.LAYER_NAMES[code % 3])
                try:
                    self.transact(P.cmd_set_area(payload))
                except CommandError as e:
                    self.log("%s: save failed (%s)" % (label, e), "error")
                    results.append({"code": code, "ok": False, "msg": str(e)})
                    break
                time.sleep(1.5 if shape == P.SHAPE_POLYGON else 0.8)
                # read back and verify
                ok_rb = True
                try:
                    fr = self.transact(P.cmd_get_area(code))
                    a = P.parse_area_f4_01(fr, self.version)
                    self.areas[code] = a
                    ok_rb = (a.shape == shape and [tuple(p) for p in a.points] == pts)
                except CommandError:
                    ok_rb = False
                    self.areas[code] = P.Area(code, shape, 0, 0, pts)
                if ok_rb:
                    self.log("%s: saved successfully (read-back verified)" % label)
                else:
                    self.log("%s: saved, but read-back differs - check the area" % label, "warn")
                results.append({"code": code, "ok": True, "verified": ok_rb})
        finally:
            for _ in range(2):  # StartRadarData x2
                try:
                    self.send_raw(P.cmd_monitor(True))
                except Exception:
                    pass
                time.sleep(0.4)
            self.monitoring = True
            self.publish("areas", {"areas": [a.to_json() for a in self.areas]})
            self._op_done()
        return results

    # ---------------------------------------------------------- parameters
    def _unlocked(self, fn):
        self.transact(P.cmd_lock(False))
        try:
            return fn()
        finally:
            try:
                self.transact(P.cmd_lock(True))
            except CommandError:
                self.log("Warning: re-locking parameters failed", "warn")

    def get_params(self) -> dict:
        self._op("Reading parameters")
        out: dict = {}
        try:
            def q(name, fn):
                try:
                    fn()
                except (CommandError, IndexError, ValueError) as e:
                    out.setdefault("errors", []).append("%s: %s" % (name, e))

            def width():
                fr = self.transact(P.cmd_get_detect_width())
                if len(fr) == 19 or len(fr) < 10 + 64:
                    out["detect_width"] = struct.unpack(">i", fr[10:14])[0]
                else:
                    out["detect_width_groups"] = [struct.unpack(">i", fr[10 + 4 * k:14 + 4 * k])[0] for k in range(16)]
                    out["detect_width"] = out["detect_width_groups"][0]
            q("detection width", width)

            def recov():
                fr = self.transact(P.cmd_get_recovery_delay())
                out["recovery_delay"] = (fr[10] << 8) | fr[11]
            q("recovery delay", recov)

            def levels():
                fr = self.transact(P.cmd_get_detect_level(48))
                n = fr[10]
                resp, sens = [], []
                i = 11
                for _ in range(n):
                    resp.append(fr[i]); sens.append(fr[i + 1]); i += 2
                out["response_levels"] = resp
                out["sensitivity_levels"] = sens
            q("response time / sensitivity", levels)

            def light():
                fr = self.transact(P.cmd_get_indicator())
                out["indicator"] = [fr[10], fr[11], fr[12]]
            q("indicator light", light)

            def enable():
                fr = self.transact(P.cmd_get_area_enable())
                out["area_enable"] = fr[10]
            q("area detection enable", enable)

            def scan():
                fr = self.transact(P.cmd_get_scan_area())
                self.scan_area = (P.trunc_div(P.be16(fr, 10), 100), P.trunc_div(P.be16(fr, 12), 100))
                out["scan_area"] = list(self.scan_area)
            q("scan range", scan)

            def level_type():
                fr = self._unlocked(lambda: self.transact(P.cmd_get_level_type()))
                out["level_type"] = fr[10] - 176
            q("output level type", level_type)

            if self.trigger_mode == "protocol":
                def wa():
                    fr = self.transact(P.cmd_get_work_area())
                    out["work_area_switch"] = fr[10]
                q("work area", wa)
            self.log("Parameters read" + (" (with %d error(s))" % len(out["errors"]) if out.get("errors") else ""))
        finally:
            self._op_done()
        return out

    def set_param(self, name: str, v: dict) -> str:
        self._op("Writing parameter")
        try:
            if name == "detect_width":
                mm = int(v["value"])
                if mm not in P.DETECTION_WIDTHS_MM:
                    raise CommandError("invalid detection width")
                self.transact(P.cmd_set_detect_width(mm))
                msg = "Minimum detection width set to %d mm" % mm
            elif name == "recovery_delay":
                ms = int(v["value"])
                if not 0 <= ms <= 60000:
                    raise CommandError("recovery delay must be 0-60000 ms")
                self.transact(P.cmd_set_recovery_delay(ms))
                msg = "Recovery delay set to %d ms" % ms
            elif name == "detect_level":
                resp = int(v["response"]); sens = int(v["sensitivity"])
                if not (1 <= resp <= 9 and 1 <= sens <= 9):
                    raise CommandError("levels must be 1-9")
                if v.get("all"):
                    for area in range(P.AREAS):
                        self.transact(P.cmd_set_detect_level(area, resp, sens))
                    msg = "All 48 areas: response %d ms, sensitivity level %d" % (P.RESPONSE_TIMES_MS[resp - 1], sens)
                else:
                    area = int(v["group"]) * 3 + int(v["layer"])
                    if not 0 <= area < 48:
                        raise CommandError("invalid area")
                    self.transact(P.cmd_set_detect_level(area, resp, sens))
                    msg = "Group %d %s layer: response %d ms, sensitivity level %d" % (
                        area // 3 + 1, P.LAYER_NAMES[area % 3], P.RESPONSE_TIMES_MS[resp - 1], sens)
            elif name == "indicator":
                o, m, i = (int(x) for x in v["value"])
                self.transact(P.cmd_set_indicator(o, m, i))
                msg = "Indicator colours set"
            elif name == "area_enable":
                self.transact(P.cmd_set_area_enable(int(v["value"])))
                msg = "Area detection %s" % ("enabled" if int(v["value"]) else "disabled")
            elif name == "scan_area":
                s, e = int(v["start"]), int(v["end"])
                if not (-45 <= s < e <= 225):
                    raise CommandError("scan range must be within -45..225 deg and start < end")
                self.transact(P.cmd_set_scan_angle(s, e))
                self.scan_area = (s, e)
                msg = "Scan range set to %d..%d deg" % (s, e)
            elif name == "level_type":
                t = int(v["value"])
                if not 0 <= t < len(P.LEVEL_TYPES):
                    raise CommandError("invalid level type")
                self._unlocked(lambda: self.transact(P.cmd_set_level_type(t)))
                msg = "Output level type set to %s" % P.LEVEL_TYPES[t]
            elif name == "work_area_switch":
                if self.trigger_mode != "protocol":
                    raise CommandError("this firmware switches area groups through the I/O inputs")
                self.transact(P.cmd_set_work_area(int(v["value"])))
                msg = "Work area switched to group %d" % (int(v["value"]) + 1)
            else:
                raise CommandError("unknown parameter %s" % name)
            self.log(msg)
            return msg
        except CommandError as e:
            self.log("Setting failed: %s" % e, "error")
            raise
        finally:
            self._op_done()

    # ------------------------------------------------------ export / import
    def export_ini(self, chinese_sections: bool = True) -> bytes:
        """MainWindow.Export (+ the F31 extras) -> INI bytes."""
        self._op("Exporting")
        try:
            exp = None
            for _ in range(3):
                try:
                    fr = self.transact(P.cmd_export_config(), timeout=1.5, attempts=1)
                    exp = P.parse_export_f4_0b(fr)
                    break
                except (CommandError, ValueError, IndexError):
                    continue
            if exp is None:
                self.log("Export frame not available - building the file from individual queries", "warn")
                exp = self._export_fallback()
            else:
                self.areas = sorted(exp.areas, key=lambda a: a.code)
            extras = {}
            def lt():
                fr = self.transact(P.cmd_get_level_type())
                extras["LevelType"] = str(fr[10] - 176)
                fr = self.transact(P.cmd_get_resolution())
                idx = (fr[10] << 8) | fr[11]
                extras["AngleResolution"] = inifile.fmt_num(P.ANGLE_RESOLUTIONS[idx] * 100.0) if idx < len(P.ANGLE_RESOLUTIONS) else str(idx)
            self._unlocked(lt)
            fr = self.transact(P.cmd_get_area_enable())
            extras["DetectionEnable"] = str(fr[10])
            fr = self.transact(P.cmd_get_indicator())
            extras["OuLamp"], extras["MiLamp"], extras["InLamp"] = str(fr[10]), str(fr[11]), str(fr[12])
            extras["StartAngle"], extras["EndAngle"] = str(self.scan_area[0]), str(self.scan_area[1])
            data = inifile.build_ini(exp, extras, chinese_sections)
            self.log("Export command completed")
            return data
        finally:
            self._op_done()

    def _export_fallback(self) -> P.ExportData:
        """ExpTitle/ExpShadeData/ExpPackPoint/ExpEnvironment."""
        areas = []
        for code in range(P.AREAS):
            fr = self.transact(P.cmd_get_area(code))
            areas.append(P.parse_area_f4_01(fr, self.version))
        self.areas = areas
        fr = self.transact(P.cmd_get_detect_level(48))
        n = fr[10]
        packs = [fr[11 + 2 * k] for k in range(n)]
        points = [fr[12 + 2 * k] for k in range(n)]
        fr = self.transact(P.cmd_get_recovery_delay())
        rec = (fr[10] << 8) | fr[11]
        fr = self.transact(P.cmd_get_detect_width())
        width = struct.unpack(">i", fr[10:14])[0]
        env = ["0,0," + "[0,0,0,]," * 8 for _ in range(16)]
        return P.ExportData(areas, packs, points, rec, width, 0, env)

    def import_ini(self, raw: bytes, progress: Callable[[str], None]) -> str:
        """WinImpExp.Import + F3X_Import + NetInfo."""
        cfg = inifile.parse_ini(raw)
        if cfg.laser_type != "LR-1008":
            raise CommandError("The file does not match the radar model (file is for %r)" % cfg.laser_type)
        self._op("Importing")
        try:
            if cfg.extras_complete():
                progress("Writing output level type, resolution, enable, lamps and scan range...")
                ex = cfg.extras
                self.transact(P.cmd_lock(False))
                self.transact(P.cmd_set_level_type(int(ex["LevelType"])))
                res = float(ex["AngleResolution"]) / 100.0
                idx = next((i for i, r in enumerate(P.ANGLE_RESOLUTIONS) if abs(r - res) < 1e-9), None)
                if idx is None:
                    raise CommandError("unsupported AngleResolution %s" % ex["AngleResolution"])
                self.transact(P.cmd_set_resolution(idx))
                self.transact(P.cmd_lock(True))
                self.transact(P.cmd_set_area_enable(int(ex["DetectionEnable"])))
                self.transact(P.cmd_set_indicator(int(ex["OuLamp"]), int(ex["MiLamp"]), int(ex["InLamp"])))
                self.transact(P.cmd_set_scan_angle(int(ex["StartAngle"]), int(ex["EndAngle"])))
            else:
                self.log("File has no LevelType/AngleResolution/lamp/scan-range entries - those settings are left unchanged", "warn")
            payload = P.encode_import(cfg.areas, cfg.packs, cfg.points, cfg.recovery, cfg.min_width,
                                      cfg.inher_inside, cfg.inher_env)
            frame = P.cmd_import_config(payload)
            if len(frame) > 2560:
                return self._import_piecewise(cfg, progress)
            progress("Stopping monitoring...")
            self.transact(P.cmd_monitor(False))
            self.monitoring = False
            time.sleep(0.5)
            progress("Package sent. The radar is saving data - do not power off (can take ~150 s)...")
            w = {"ev": threading.Event(), "frame": None}
            with self.wait_lock:
                self.waiters.setdefault(b"\xF3\x0B", []).append(w)
            self.send_raw(frame)
            w["ev"].wait(155)
            with self.wait_lock:
                lst = self.waiters.get(b"\xF3\x0B", [])
                if w in lst:
                    lst.remove(w)
            fr = w["frame"]
            if fr is None or fr[10] != 0:
                raise CommandError("Import command failed. Please check the file and import again")
            msg = "The import command has been completed. Please restart the device!"
            self.log(msg)
            self.areas = sorted(cfg.areas, key=lambda a: a.code)
            self.publish("areas", {"areas": [a.to_json() for a in self.areas]})
            return msg
        finally:
            self._op_done()

    def _import_piecewise(self, cfg, progress) -> str:
        progress("Package too large for one frame - writing area by area...")
        self.transact(P.cmd_monitor(False))
        for a in cfg.areas:
            progress("Writing area %d/48..." % (a.code + 1))
            self.transact(P.cmd_set_area(P.encode_area(a.code, a.shape, a.points)))
        for k in range(48):
            self.transact(P.cmd_set_detect_level(k, cfg.packs[k], cfg.points[k]))
        self.transact(P.cmd_set_recovery_delay(cfg.recovery))
        self.transact(P.cmd_set_detect_width(cfg.min_width))
        msg = "The import command has been completed. Please restart the device!"
        self.log(msg)
        return msg
