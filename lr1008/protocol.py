"""
LR-1008 (internal model code "F31") serial protocol.

Everything in here is a straight port of the vendor's Windows tool
(CoordinateSystem.exe v1.1.25 + LidarDealLib.dll), restricted to the
code paths that run for the LR-1008. Comments reference the original
C# method names so behaviour can be cross-checked.

Frame layout (OrderList / Framing.Frame):
    head(4) | cmd(2) | total_len(4, BE) | payload | xor(1) | tail(4)
    total_len = 15 + len(payload)
    xor is over cmd + len + payload
    "out" frames: AA 88 88 AA ... 88 AA AA 88
    "in"  frames: AA 77 77 AA ... 77 AA AA 77
The host uses both header styles depending on the command; the lidar
answers with either. Responses are cmd[0] + 0x10 (A2->B2, E3->F3, ...).

Coordinates: everything stored on the device is in centimetres in the
device's own frame (dx, dy) where a return at polar (rho, theta) sits at
dx = -rho*cos(theta), dy = rho*sin(theta). On screen (normal mounting)
the vendor tool draws X = -dx, Y = dy, i.e. theta = 0 deg is to the right
and 90 deg straight ahead.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

HEAD_OUT = bytes.fromhex("AA8888AA")
TAIL_OUT = bytes.fromhex("88AAAA88")
HEAD_IN = bytes.fromhex("AA7777AA")
TAIL_IN = bytes.fromhex("77AAAA77")

MAX_FRAME = 0x2000  # LidarDealLib ring-buffer slot size

SHAPE_RECT = 0
SHAPE_SECTOR = 1
SHAPE_POLYGON = 5
SHAPE_NAMES = {SHAPE_RECT: "rectangle", SHAPE_SECTOR: "sector", SHAPE_POLYGON: "polygon"}

LAYER_NAMES = ["outer", "middle", "inner"]
GROUPS = 16
LAYERS = 3
AREAS = GROUPS * LAYERS  # 48

MAX_DISTANCE_CM = 2500  # IRadar_0XD9_0X0C forces 2500 for F31
MIN_ANGLE = -45.0
MAX_ANGLE = 225.0
POLYGON_MAX_VERTICES = 16  # sideModel 16

DETECTION_WIDTHS_MM = [0, 30, 40, 50, 70, 150, 170, 190, 210, 250]  # WinAbout.bufWidth
RESPONSE_TIMES_MS = [60, 120, 180, 240, 300, 360, 420, 480, 540]  # level 1..9
INDICATOR_COLORS = ["White", "Green", "Blue", "Red", "Purple", "Yellow", "Cyan"]
LEVEL_TYPES = [  # WinAbout.CBLevel (Err, In, Mid, Out levels when not triggered)
    "Lo Lo Lo Lo", "Hi Hi Hi Hi", "Lo Lo Hi Lo", "Lo Lo Hi Hi",
    "Lo Hi Lo Lo", "Lo Hi Lo Hi", "Lo Hi Hi Lo", "Lo Hi Hi Hi",
    "Hi Lo Lo Lo", "Hi Lo Lo Hi", "Hi Lo Hi Lo", "Hi Lo Hi Hi",
    "Hi Hi Lo Lo", "Hi Hi Lo Hi", "Hi Hi Hi Lo", "Lo Lo Lo Hi",
]
ANGLE_RESOLUTIONS = [0.5, 0.33, 0.25, 0.125, 0.1, 1.0, 2.0, 4.0, 0.2, 0.17]

ERROR_CODES = {
    0: "No error",
    1: "Possible foreign object blocking the window",
    2: "Abnormal operating temperature",
    3: "PLD voltage abnormal",
    4: "APD voltage abnormal",
    5: "Network connection abnormal",
    6: "Unauthorised",
    7: "Safety MCU voltage too low",
    8: "Safety MCU voltage too high",
    9: "FRAM write error",
    10: "Gate delay calculation failed",
    51: "Transmit signal abnormal",
    52: "Receive signal abnormal",
    53: "Motor speed abnormal",
    54: "Temperature control abnormal",
    55: "Voltage control abnormal",
    56: "Internal communication abnormal",
    57: "Encoder edge abnormal",
    58: "Temperature sensor abnormal",
    59: "Network interruption count (not a device fault)",
    60: "System run-LED control got no reply",
    61: "FRAM data abnormal",
    62: "I/O control chip communication abnormal",
    63: "OSSD power supply stopped",
    64: "MC33978 read address error",
    65: "A/B area level setting abnormal",
    66: "Input state parsing abnormal",
    67: "Area selection ID abnormal",
    68: "Area detection algorithm alarm",
    70: "I/O output state abnormal",
    71: "Flash run-parameter check failed",
    72: "Flash area-parameter check failed",
    79: "MCU UART communication abnormal",
}


# --------------------------------------------------------------------------
# Framing
# --------------------------------------------------------------------------

def frame(cmd: str, payload: Optional[bytes] = None, out: bool = True) -> bytes:
    """Framing.Frame(order, data, isInOut) - out=True <=> isInOut=1."""
    payload = payload or b""
    body = bytes.fromhex(cmd.replace(" ", "")) + struct.pack(">I", 15 + len(payload)) + payload
    x = 0
    for b in body:
        x ^= b
    if out:
        return HEAD_OUT + body + bytes([x]) + TAIL_OUT
    return HEAD_IN + body + bytes([x]) + TAIL_IN


def response_cmd(cmd: bytes) -> bytes:
    return bytes([(cmd[0] + 0x10) & 0xFF, cmd[1]])


class FrameParser:
    """Byte-stream reassembler, equivalent to the receive thread in
    LidarDealLib.dll (accepts both header styles, checks the matching tail,
    ignores the checksum exactly like the DLL does)."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data: bytes) -> List[bytes]:
        self.buf += data
        out: List[bytes] = []
        while True:
            i_out = self.buf.find(HEAD_OUT)
            i_in = self.buf.find(HEAD_IN)
            cands = [i for i in (i_out, i_in) if i >= 0]
            if not cands:
                # keep a possible partial header at the end
                if len(self.buf) > 3:
                    del self.buf[:-3]
                return out
            i = min(cands)
            if i > 0:
                del self.buf[:i]
            if len(self.buf) < 10:
                return out
            length = struct.unpack(">I", self.buf[6:10])[0]
            if length < 15 or length > MAX_FRAME:
                del self.buf[:4]
                continue
            if len(self.buf) < length:
                return out
            fr = bytes(self.buf[:length])
            tail = TAIL_OUT if fr[:4] == HEAD_OUT else TAIL_IN
            if fr[-4:] != tail:
                del self.buf[:4]
                continue
            del self.buf[:length]
            out.append(fr)


def s16(hi: int, lo: int) -> int:
    v = (hi << 8) | lo
    return v - 0x10000 if v & 0x8000 else v


def le16(buf: bytes, i: int) -> int:
    return s16(buf[i + 1], buf[i])


def be16(buf: bytes, i: int) -> int:
    return s16(buf[i], buf[i + 1])


def trunc_div(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


# --------------------------------------------------------------------------
# Commands (OrderList.*)
# --------------------------------------------------------------------------

def cmd_get_version():            return frame("A2 10", None, True)          # GetByte_A2_10
def cmd_get_function_model():     return frame("A2 12", None, False)         # GetByte_A2_12
def cmd_lock(lock: bool):         # GetByte_A1_14("00"/"01")
    return frame("A1 14", bytes.fromhex("BB4444BB" + ("01" if lock else "00") + "44BBBB44"), False)
def cmd_monitor(on: bool):        return frame("E3 07", bytes([1 if on else 0]), True)  # GetByte_E3_07
def cmd_get_scan_area():          return frame("C4 01", None, False)         # GetByte_C4_01
def cmd_get_max_distance():       return frame("C9 0C", None, False)         # GetByte_C9_0C
def cmd_report_channel(mode: int):return frame("A1 13", bytes([mode]), False)  # GetByte_A1_13
def cmd_export_config():          return frame("E4 0B", None, True)          # GetExportConfig_E4_0B
def cmd_import_config(p: bytes):  return frame("E3 0B", p, True)             # ImportConfig_E3_0B
def cmd_get_area(code: int):      return frame("E4 01", bytes([code]), True)  # GetByte_E4_01
def cmd_set_area(p: bytes):       return frame("E3 01", p, True)             # GetByte_E3_01
def cmd_set_detect_width(mm: int):return frame("E3 0C", struct.pack(">i", mm), True)  # GetByte_E3_0C(width)
def cmd_get_detect_width():       return frame("E4 0C", None, True)
def cmd_set_recovery_delay(ms: int): return frame("E3 05", struct.pack(">H", ms & 0xFFFF), True)  # v>=20211213
def cmd_get_recovery_delay():     return frame("E4 05", None, True)
def cmd_set_detect_level(area: int, resp: int, sens: int):  # GetByte_E3_04, LidarDectVersionType 1
    return frame("E3 04", bytes([area, resp, sens]), True)
def cmd_get_detect_level(area: int):  return frame("E4 04", bytes([area]), True)  # 48 => all
def cmd_set_work_area(group: int):    return frame("E3 13", bytes([group]), True)
def cmd_get_work_area():              return frame("E4 13", None, True)
def cmd_set_indicator(o: int, m: int, i: int): return frame("E3 11", bytes([o, m, i]), True)
def cmd_get_indicator():              return bytes.fromhex("AA8888AAE4110000000FFA88AAAA88")
def cmd_set_area_enable(en: int):     return frame("E3 12", bytes([en]), True)
def cmd_get_area_enable():            return frame("E4 12", None, True)
def cmd_set_level_type(t: int):       return frame("C8 0F", bytes([t + 176]), False)
def cmd_get_level_type():             return frame("C9 0F", None, False)
def cmd_set_resolution(idx: int):     return frame("C3 0A", struct.pack(">H", idx), False)
def cmd_get_resolution():             return frame("C4 0A", None, False)


def cmd_set_scan_angle(start: int, end: int) -> bytes:  # Set_AngleRange_A1_04
    return frame("A1 04", struct.pack(">hh", start * 100, end * 100), True)


# commands whose reply carries a status byte at [10] (0 = OK)
STATUS_REPLIES = {"B1", "B3", "D3", "D8", "F3"}


def reply_ok(fr: bytes) -> bool:
    if "%02X" % fr[4] in STATUS_REPLIES:
        return len(fr) > 10 and fr[10] == 0
    return True


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------

def parse_version(fr: bytes) -> Tuple[str, str, int]:
    """IRadar_0XB2_0X10 -> (version string, serial no, yyyymmdd)."""
    raw = fr[10:60].split(b"\x00")[0]
    text = raw.decode("latin-1", "replace")
    serial = fr[64:68].hex().upper() if len(fr) >= 68 else ""
    parts = text.split("_")
    ver = 0
    for p in (parts[-1:] + parts[-2:-1] + parts[-3:-2]):
        try:
            ver = int(p[:8])
            break
        except ValueError:
            continue
    return text, serial, ver


def model_code(version_text: str) -> str:
    parts = version_text.split("_")
    return parts[1] if len(parts) > 1 else ""


def step_width(value: int) -> float:  # MainWindow.StepWidth
    if value > 10:
        value //= 100
    return {0: 0.5, 1: 0.33, 2: 0.25, 3: 0.125, 4: 0.1, 5: 1.0, 6: 2.0, 7: 4.0, 8: 0.2, 9: 0.17}.get(value, 0.0)


def _angles(start: int, step: float, n: int) -> List[float]:
    """Replicates the angle generator used by all D5 handlers, including
    the 0.33/0.34 decimal stepping."""
    out = []
    if step == 0.33:
        acc = Decimal(0)
        for i in range(n):
            if i == 0:
                acc += Decimal(start)
            elif (i - 1) % 3 == 0:
                acc += Decimal("0.34") if acc < 0 else Decimal("0.33")
            elif (i - 2) % 3 == 0:
                acc += Decimal("0.33")
            else:
                acc += Decimal("0.33") if acc < 0 else Decimal("0.34")
            out.append(float(acc))
    else:
        out = [start + i * step for i in range(n)]
    return out


def _scan_header(fr: bytes) -> Tuple[int, float, int, int]:
    i = 12
    start = trunc_div(be16(fr, i), 100)
    step = step_width((fr[i + 2] << 8) | fr[i + 3])
    count = (fr[i + 4] << 8) | fr[i + 5]
    return start, step, count, i + 6


def parse_scan_d5_01(fr: bytes) -> dict:
    """IRadar_0XD5_0X01 (F31: big-endian, value/10 -> cm)."""
    start, step, n, i = _scan_header(fr)
    n = max(0, min(n, (len(fr) - 5 - 18) // 2))
    dist = [((fr[18 + 2 * k] << 8) | fr[19 + 2 * k]) // 10 for k in range(n)]
    return {"angles": _angles(start, step, n), "dist": dist}


def parse_scan_d5_03(fr: bytes) -> dict:
    """IRadar_0XD5_0X03 (distance + intensity)."""
    start, step, n, i = _scan_header(fr)
    n = max(0, min(n, (len(fr) - 5 - 18) // 4))
    dist = [((fr[18 + 2 * k] << 8) | fr[19 + 2 * k]) // 10 for k in range(n)]
    return {"angles": _angles(start, step, n), "dist": dist}


def parse_scan_d5_0b(fr: bytes) -> Tuple[dict, int]:
    """IRadar_0XD5_0X0B: little-endian distances followed by a merged
    D5 08 status block. Returns (scan, index_of_status_block)."""
    start, step, n, i = _scan_header(fr)
    n = max(0, min(n, (len(fr) - 5 - i) // 2))
    dist = [(fr[i + 2 * k + 1] << 8) | fr[i + 2 * k] for k in range(n)]
    return {"angles": _angles(start, step, n), "dist": dist}, i + 2 * n + 1


def read_shape(buf: bytes, shape: int, i: int) -> Tuple[List[Tuple[int, int]], int, int]:
    """MainWindow.RadarShade for sideModel 16. Returns device-frame points
    (dx, dy), new index and polygon reserved word."""
    pts: List[Tuple[int, int]] = []
    reserved = 0
    if shape in (0, 2):
        for _ in range(4):
            pts.append((le16(buf, i), le16(buf, i + 2)))
            i += 4
    elif shape == 1:
        for _ in range(2):
            pts.append((le16(buf, i), le16(buf, i + 2)))
            i += 4
    elif shape == 3:
        i += 2
        for _ in range(2):
            pts.append((le16(buf, i), le16(buf, i + 2)))
            i += 4
    elif shape == 4:
        i += 10
    elif shape == 5:
        reserved = le16(buf, i)
        n = le16(buf, i + 2)
        i += 4
        for _ in range(max(0, n)):
            pts.append((le16(buf, i), le16(buf, i + 2)))
            i += 4
    return pts, i, reserved


@dataclass
class Area:
    code: int                     # 0..47 = group*3 + layer
    shape: int = -1               # 0 rect, 1 sector, 5 polygon, -1 unknown
    start: int = 0                # angle*100 as stored
    end: int = 0
    points: List[Tuple[int, int]] = field(default_factory=list)  # device frame, stored order
    reserved: int = 0

    def to_json(self):
        return {"code": self.code, "group": self.code // 3, "layer": self.code % 3,
                "shape": self.shape, "start": self.start, "end": self.end,
                "points": [list(p) for p in self.points]}


def parse_area_f4_01(fr: bytes, version: int) -> Area:
    """IRadar_0XF4_0X01."""
    i = 10
    code = fr[i]
    i += 4 if version >= 20211213 else 3
    i += 1
    shape = fr[i]
    i += 1
    start = be16(fr, i)
    end = be16(fr, i + 2)
    i += 4
    pts, i, res = read_shape(fr, shape, i)
    return Area(code, shape, start, end, pts, res)


@dataclass
class ExportData:
    areas: List[Area]
    packs: List[int]
    points: List[int]
    recovery_delay: int
    min_width: int
    inher_inside: int
    inher_env: List[str]


def parse_export_f4_0b(fr: bytes) -> ExportData:
    """IRadar_0XF4_0X0B + RadraExportConfig.ExportAnalysis_F30_F31."""
    i = 10
    count = fr[i]
    if count != 48:
        raise ValueError("unexpected area count %d in export frame" % count)
    i += 1
    areas = []
    for _ in range(count):
        code = fr[i]; i += 1
        shape = fr[i]; i += 1
        start = be16(fr, i); i += 2
        end = be16(fr, i); i += 2
        pts, i, res = read_shape(fr, shape, i)
        areas.append(Area(code, shape, start, end, pts, res))
    packs, points = [], []
    for _ in range(count):
        i += 1                      # index byte
        packs.append(fr[i]); i += 1
        points.append(fr[i]); i += 1
    recovery = be16(fr, i); i += 2
    min_width = struct.unpack(">i", fr[i:i + 4])[0]; i += 4
    inher_inside = fr[i]; i += 1
    n_env = fr[i]
    env = []
    for _ in range(16):
        i += 1                      # index
        i += 1
        a = fr[i]
        b = be16(fr, i + 1); i += 2
        vals = []
        for _ in range(24):
            vals.append(be16(fr, i + 1)); i += 2
        s = "%d,%d," % (a, b)
        for k in range(0, 24, 3):
            s += "[%d,%d,%d,]," % (vals[k], vals[k + 1], vals[k + 2])
        env.append(s)
    return ExportData(areas, packs, points, recovery, min_width, inher_inside, env)


def parse_status_d5_08(fr: bytes, idx: int, merged: bool, version: int) -> dict:
    """IRadar_0XD5_0X08 for F31 (productID 6, sideModel 16).
    Returns work area, the six area blocks it carries, error code and I/O."""
    work_area = fr[idx + 2]
    target = fr[idx + 53]
    i = idx + 54
    i += 23 if merged else 17
    i += 1
    blocks = []
    for _ in range(6):
        hdr = 4 if version >= 20211213 else 3
        code = fr[i]
        i += hdr
        i += 1
        shape = fr[i]
        a0 = be16(fr, i + 1)
        a1 = be16(fr, i + 3)
        i += 5
        pts, i, _ = read_shape(fr, shape, i)
        blocks.append({"code": code, "shape": shape, "start": a0, "end": a1, "points": pts})
    i += 2
    err = struct.unpack(">I", fr[i:i + 4])[0]
    i += 4
    inputs = [fr[i + 3], fr[i + 2], fr[i + 1], fr[i]]     # IN1..IN4
    o11, o10, o8, o9 = fr[i + 4], fr[i + 5], fr[i + 6], fr[i + 7]
    # OutInStatus(..., outIndexOne=o9, outIndexTwo=o8, outIndexThree=o10, ...)
    # OUT1 <- outIndexThree, OUT2 <- outIndexTwo, OUT3 <- outIndexOne ; 0 => triggered
    outputs_triggered = [o10 == 0, o8 == 0, o9 == 0]
    return {"work_area": work_area, "target": target, "blocks": blocks, "error": err,
            "inputs": [v != 0 for v in inputs], "outputs": outputs_triggered}


def parse_trigger_d5_0e(fr: bytes) -> dict:
    """IRadar_0XD5_0X0E - per-layer trigger state and nearest hit."""
    i = 10
    st = {0: "not enabled", 1: "clear", 2: "TRIGGERED"}
    d = {"status_ok": fr[i] == 0, "group": fr[i + 1]}
    layers = []
    for k in range(3):
        layers.append({"state": st.get(fr[i + 2 + k], str(fr[i + 2 + k]))})
    j = i + 5
    for k in range(3):
        layers[k]["min_angle"] = trunc_div(be16(fr, j), 100)
        layers[k]["min_dist"] = be16(fr, j + 2)
        j += 4
    d["layers"] = layers
    return d


# --------------------------------------------------------------------------
# Area encoding (RadarShapeSet.DrawShade, isTurn = false, sideModel 16)
# --------------------------------------------------------------------------

def neg_hex16(v: int) -> bytes:
    """TypeCast.NegativeToHexString(v, 2) -> 2 bytes BE two's complement."""
    return struct.pack(">H", v & 0xFFFF)


def polar_of_ui(x: float, y: float) -> Tuple[float, float]:
    """TransCoordinate.GetPolarCoordinates -> (rho, theta)."""
    if x == 0 and y == 0:
        return 0.0, 0.0
    r = math.sqrt(x * x + y * y)
    a = math.degrees(math.acos(max(-1.0, min(1.0, x / r))))
    if y >= 0:
        t = 180.0 - a
    elif x >= 0:
        t = 180.0 + a
    else:
        t = a - 180.0
    return r, t


def device_angle(dx: float, dy: float) -> float:
    """Angle (deg) the lidar uses for a device-frame point."""
    r, t = polar_of_ui(-dx, dy)
    if r == 0:
        return 0.0
    return 180.0 - t


class AreaError(ValueError):
    pass


def encode_area(code: int, shape: int, dev_points: List[Tuple[int, int]]) -> bytes:
    """Build the E3 01 payload from device-frame points given in *stored*
    order (the order E4 01 / E4 0B return them):
      rect:    [(R,B),(L,B),(R,T),(L,T)] in screen coords, i.e. any 4 corners
      sector:  [P(start), P(end)]
      polygon: vertices without the implicit origin
    The function re-creates the vendor tool's radraList ordering and then
    follows DrawShade() byte for byte."""
    ui = [(-float(dx), float(dy)) for dx, dy in dev_points]  # screen coords (normal mount)
    if shape == SHAPE_RECT:
        if len(ui) != 4:
            raise AreaError("rectangle needs 4 points")
        xs = sorted({p[0] for p in ui})
        ys = sorted({p[1] for p in ui})
        if len(xs) != 2 or len(ys) != 2:
            raise AreaError("Drawing failure: vertex coincidence (rectangle must be axis-aligned with non-zero size)")
        L, R = xs
        B, T = ys
        # radraList order BR, BL, TL, TR; DrawShade swaps [2],[3]
        rl = [(R, B), (L, B), (L, T), (R, T)]
        if rl[0][1] == rl[3][1] or rl[1][1] == rl[2][1] or rl[0][0] == rl[1][0] or rl[2][0] == rl[3][0]:
            raise AreaError("Drawing failure: vertex coincidence")
        if rl[0][0] > 0 and rl[1][0] < 0 and rl[1][1] < 0 and rl[0][1] < 0:
            raise AreaError("Drawing failure: vertices can not be set to the blind area")
        pts = [rl[0], rl[1], rl[3], rl[2]]
        shape_byte = 0
        poly_hdr = b""
    elif shape == SHAPE_SECTOR:
        if len(ui) != 2:
            raise AreaError("sector needs 2 points")
        # radraList = [P(end), P(start)]; DrawShade swaps -> [P(start), P(end)]
        pts = [ui[0], ui[1]]
        shape_byte = 1
        poly_hdr = b""
    elif shape == SHAPE_POLYGON:
        if len(ui) > POLYGON_MAX_VERTICES:
            raise AreaError("Drawing failure: a polygon has up to 16 sides")
        if len(ui) < 2:
            raise AreaError("polygon needs at least 2 vertices (plus the lidar origin)")
        pts = list(ui)
        shape_byte = 5
        poly_hdr = bytes([0, 0, len(pts), 0])
    else:
        raise AreaError("unknown shape %r" % shape)

    if shape == SHAPE_POLYGON:
        count_words = (len(pts) + 1) * 2
    else:
        count_words = len(pts) * 2
    body = struct.pack("<H", count_words) + poly_hdr
    angles: List[int] = []
    for (x, y) in pts:
        r, t = polar_of_ui(x, y)
        dev_x = -x
        t = 0.0 if (t == 0 and r == 0) else 180.0 - t
        if r > MAX_DISTANCE_CM:
            raise AreaError("Drawing failed: point (%d, %d) is beyond the %d cm range" % (dev_x, y, MAX_DISTANCE_CM))
        if t < MIN_ANGLE or t > MAX_ANGLE:
            raise AreaError("Drawing failure: vertex (%d, %d) at %.1f deg is in the blind area (-45..225 deg)" % (dev_x, y, t))
        if r != 0:
            angles.append(int(t * 100.0))
        xi, yi = int(dev_x), int(y)
        if xi != dev_x or yi != y:
            raise AreaError("coordinates must be whole centimetres")
        body += struct.pack("<hh", xi, yi)
    if not angles:
        raise AreaError("area has no valid vertices")
    if shape == SHAPE_POLYGON:
        for a, b in zip(angles, angles[1:]):
            if abs(abs(trunc_div(a, 100)) - abs(trunc_div(b, 100))) > 180:
                raise AreaError("Drawing failure: a polygon can not span the blind area")
    payload = bytes([code, 0x01, shape_byte]) + neg_hex16(min(angles)) + neg_hex16(max(angles)) + body
    return payload


def sort_polygon(dev_points: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    return sorted(dev_points, key=lambda p: device_angle(*p))


def sector_points(radius: float, start_deg: float, end_deg: float) -> List[Tuple[int, int]]:
    """F30SectorSetting_Click -> device-frame [P(start), P(end)]."""
    def p(a):
        x = radius * math.cos(math.radians(a))
        y = radius * math.sin(math.radians(a))
        return (int(round(-x)), int(round(y)))
    return [p(start_deg), p(end_deg)]


# --------------------------------------------------------------------------
# Import package (WinImpExp.F3X_Import) - E3 0B payload
# --------------------------------------------------------------------------

def encode_import(areas: List[Area], packs: List[int], points: List[int], recovery: int,
                  min_width: int, inher_inside: int, inher_env: List[str]) -> bytes:
    out = bytearray([48])
    for a in areas:
        out += bytes([a.code, a.shape]) + neg_hex16(a.start) + neg_hex16(a.end)
        if a.shape == SHAPE_POLYGON:
            out += bytes([0, 0, len(a.points), 0])
        for (x, y) in a.points:
            out += struct.pack("<hh", x, y)
    for k in range(48):
        out += bytes([k, packs[k] & 0xFF])
    for k in range(48):
        out += bytes([k, points[k] & 0xFF])
    out += neg_hex16(recovery)
    out += struct.pack(">I", min_width & 0xFFFFFFFF)
    out += bytes([inher_inside & 0xFF, 16])
    for k in range(16):
        txt = inher_env[k].replace("[", "").replace("],", "")
        parts = txt.split(",")
        out += bytes([k, int(parts[0]) & 0xFF])
        out += struct.pack(">H", int(parts[1]) & 0xFFFF)
        for j in range(24):
            out += struct.pack(">H", int(parts[j + 2]) & 0xFFFF)
    return bytes(out)
