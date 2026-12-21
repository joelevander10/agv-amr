"""Wonsor LR-S005 safety laser scanner: its UDP measurement packets (pure, no ROS).

Trial on branch amr-wonsor (2026-12-17), from the LR-S005 user manual V1.01_20250808 §6. The
scanner sends its measurements as UDP packets (default: scanner 192.168.1.100, port 2368).
One packet:

  offset len  field
  0      2    identifier 0xFEAC
  2      2    protocol version (0x0301)
  4      4    packet size: header + data + CRC32
  8      2    header size HS (not fixed: the data starts at HS)
  10     1    distance ratio: distance [mm] = reading x ratio (1 on short-range units)
  11     1    data type: 0x00 distance (2 B/point), 0x01 distance + signal strength (4 B),
              0x10 angle count + distance (4 B)
  12     2    scan count (wraps at 65535)
  14     2    packet count (wraps)
  16     4    NTP64 timestamp, fraction
  20     4    NTP64 timestamp, seconds
  24     2    bit 15 rotation direction (0 CW, 1 CCW), bits 14..0 speed in rpm (the manual
                says 0.01 Hz; the real LR-S005 sends ~2010 at 33.3 scans/s, and the Wonsor
                software shows that number as RPM, bench 2026-12-21)
  26     2    points in 360 deg: the angular step is 360 / this
  28     2    input status, bits 3..0 = inputs 3..0
  30     2    output status, bits 3..0 = outputs 3..0 (the OSSDs and the SSD)
  32     4    system status: 0 = normal; bit 31 not ready, bit 0 motor, bit 1 voltage,
              bit 2 temperature, bit 3 measurement system
  36     2    scan start point number (angle = number x step)
  38     2    scan end point number
  40     2    this packet's first point number (0 = 0 deg)
  42     2    N: points in this packet
  44     4    reserved
  HS..        the points
  last 4      CRC32 (IEEE 802.3) over header + data

The manual does not give the byte order. The identifier decides it: FE AC first = big-endian,
AC FE first = little-endian. A scan arrives in several packets with the same scan count;
ScanAssembler puts them back together, one complete scan per scan count.

Angles: the scanner counts 0..360 deg with its forward axis at 180 deg and covers 45..315 deg
(manual §1.2). to_ros_angle() turns a scanner angle into the ROS one (0 = forward, + = left):
(scanner - 180) x sign, sign +1 when the angle numbers grow counter-clockwise seen from above
(the reflector turns counter-clockwise, manual §1.2). VERIFY on the vehicle with a box to the
left (INSTALL step 18): it must show at +y; if it shows at -y set angle_sign -1.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass, field

IDENT = 0xFEAC
MIN_HEADER = 44
TYPE_DIST, TYPE_DIST_SIGNAL, TYPE_ANGLE_DIST = 0x00, 0x01, 0x10
BYTES_PER_POINT = {TYPE_DIST: 2, TYPE_DIST_SIGNAL: 4, TYPE_ANGLE_DIST: 4}
FORWARD_DEG = 180.0  # the scanner's forward axis in its own angles (manual §1.2)


class PacketError(ValueError):
    pass


@dataclass
class Packet:
    endian: str  # ">" or "<"
    version: int
    header_size: int
    distance_ratio: int
    data_type: int
    scan_count: int
    packet_count: int
    stamp: float  # NTP64 as seconds (since power-up, or since 1970 when synchronised)
    ccw: bool
    speed_hz: float
    points_360: int
    inputs: int
    outputs: int
    system_status: int
    scan_start: int
    scan_end: int
    first_point: int
    n: int
    points: list[int]  # point numbers (angle = number x step)
    distances_mm: list[int]  # 0 = no return
    signals: list[int] | None = None
    crc_ok: bool | None = None  # None: not checked

    @property
    def step_deg(self) -> float:
        return 360.0 / self.points_360 if self.points_360 else 0.0


def _crc_ok(buf: bytes, size: int) -> bool:
    """CRC32 (IEEE 802.3, zlib's) over everything before the last 4 bytes, stored either way
    round (the manual names the polynomial, not the byte order)."""
    if size < 8 or size > len(buf):
        return False
    crc = zlib.crc32(buf[: size - 4]) & 0xFFFFFFFF
    tail = buf[size - 4 : size]
    return tail in (crc.to_bytes(4, "big"), crc.to_bytes(4, "little"))


def parse(buf: bytes, check_crc: bool = True) -> Packet:
    """One UDP datagram -> Packet. Raises PacketError on anything malformed."""
    if len(buf) < MIN_HEADER + 4:
        raise PacketError(f"short packet ({len(buf)} bytes)")
    if buf[0] == 0xFE and buf[1] == 0xAC:
        e = ">"
    elif buf[0] == 0xAC and buf[1] == 0xFE:
        e = "<"
    else:
        raise PacketError(f"not a Wonsor packet (starts {buf[:2].hex()})")
    (version,) = struct.unpack_from(e + "H", buf, 2)
    (size,) = struct.unpack_from(e + "I", buf, 4)
    (hs,) = struct.unpack_from(e + "H", buf, 8)
    ratio, dtype = buf[10], buf[11]
    if hs < MIN_HEADER or hs > len(buf):
        raise PacketError(f"header size {hs} out of range")
    if size > len(buf) or size < hs:
        raise PacketError(f"packet size {size} does not fit the {len(buf)} bytes received")
    if dtype not in BYTES_PER_POINT:
        raise PacketError(f"unknown data type 0x{dtype:02x}")
    scan_count, packet_count, frac, secs, speed, p360, inputs, outputs = struct.unpack_from(
        e + "HHIIHHHH", buf, 12
    )
    (status,) = struct.unpack_from(e + "I", buf, 32)
    s_start, s_end, first, n = struct.unpack_from(e + "HHHH", buf, 36)
    bpp = BYTES_PER_POINT[dtype]
    data_end = hs + n * bpp
    if data_end > size:
        raise PacketError(f"{n} points of {bpp} bytes do not fit packet size {size} (header {hs})")
    crc = _crc_ok(buf, size) if check_crc else None
    if check_crc and not crc:
        raise PacketError("CRC32 mismatch")
    pts, dist, sig = [], [], [] if dtype == TYPE_DIST_SIGNAL else None
    for i in range(n):
        off = hs + i * bpp
        if dtype == TYPE_DIST:
            (d,) = struct.unpack_from(e + "H", buf, off)
            pts.append(first + i)
        elif dtype == TYPE_DIST_SIGNAL:
            d, s = struct.unpack_from(e + "HH", buf, off)
            pts.append(first + i)
            sig.append(s)
        else:
            a, d = struct.unpack_from(e + "HH", buf, off)
            pts.append(a)
        dist.append(d * max(1, ratio))
    return Packet(
        endian=e,
        version=version,
        header_size=hs,
        distance_ratio=ratio,
        data_type=dtype,
        scan_count=scan_count,
        packet_count=packet_count,
        stamp=secs + frac / 2**32,
        ccw=bool(speed & 0x8000),
        speed_hz=(speed & 0x7FFF) / 60.0,
        points_360=p360,
        inputs=inputs & 0xF,
        outputs=outputs & 0xF,
        system_status=status,
        scan_start=s_start,
        scan_end=s_end,
        first_point=first,
        n=n,
        points=pts,
        distances_mm=dist,
        signals=sig,
        crc_ok=crc,
    )


def to_ros_angle(scanner_deg: float, sign: float = 1.0, offset_deg: float = 0.0) -> float:
    """Scanner angle (deg, forward = 180) -> ROS angle (rad, 0 = forward, + = left)."""
    a = math.radians((scanner_deg - FORWARD_DEG) * sign + offset_deg)
    return math.atan2(math.sin(a), math.cos(a))


@dataclass
class Scan:
    """One whole revolution, in ROS terms: ranges[i] at angle_min + i x increment (rad)."""

    scan_count: int
    stamp: float
    angle_min: float
    increment: float
    ranges_m: list[float]  # inf = no return
    intensities: list[float]
    outputs: int
    inputs: int
    system_status: int
    missing: int  # points of the scan that never arrived (inf in ranges_m)
    speed_hz: float


@dataclass
class ScanAssembler:
    """Puts the packets of one scan count together. add() returns the finished Scan when the
    packet carrying the scan's end point arrives, or the previous scan (with its missing
    points as no return) when a new scan count starts first. None otherwise."""

    angle_sign: float = 1.0
    angle_offset_deg: float = 0.0
    _cur: dict | None = field(default=None, repr=False)

    def add(self, p: Packet) -> Scan | None:
        out = None
        if self._cur is not None and self._cur["count"] != p.scan_count:
            out = self._finish()
        if self._cur is None:
            end = p.scan_end if p.scan_end >= p.scan_start else p.scan_end + p.points_360
            self._cur = {
                "count": p.scan_count,
                "first": p,
                "start": p.scan_start,
                "end": end,
                "dist": {},
                "sig": {},
            }
        c = self._cur
        for k, pt in enumerate(p.points):
            idx = pt if pt >= c["start"] else pt + p.points_360  # a scan across 0 deg
            if c["start"] <= idx <= c["end"]:
                c["dist"][idx] = p.distances_mm[k]
                if p.signals is not None:
                    c["sig"][idx] = p.signals[k]
        c["last"] = p
        if c["end"] in c["dist"] and out is None:
            out = self._finish()
        return out

    def _finish(self) -> Scan | None:
        c, self._cur = self._cur, None
        if c is None or not c["dist"]:
            return None
        p0, last = c["first"], c.get("last", c["first"])
        step = p0.step_deg
        if step <= 0.0:
            return None
        idx = range(c["start"], c["end"] + 1)
        rng = [(c["dist"][i] / 1000.0 if c["dist"].get(i, 0) > 0 else math.inf) for i in idx]
        sig = [float(c["sig"].get(i, 0)) for i in idx]
        missing = sum(1 for i in idx if i not in c["dist"])
        a0 = to_ros_angle(c["start"] * step, self.angle_sign, self.angle_offset_deg)
        inc = math.radians(step) * self.angle_sign
        if inc < 0:  # ROS wants a positive increment: reverse the beams
            rng.reverse()
            sig.reverse()
            a0 = a0 + inc * (len(rng) - 1)
            inc = -inc
        return Scan(
            scan_count=c["count"],
            stamp=p0.stamp,
            angle_min=a0,
            increment=inc,
            ranges_m=rng,
            intensities=sig,
            outputs=last.outputs,
            inputs=last.inputs,
            system_status=last.system_status,
            missing=missing,
            speed_hz=last.speed_hz,
        )


BITS = ("ossd1", "ossd2", "ssd")


def output_states(outputs: int, bits: dict[str, int], active_high: bool = True) -> dict[str, bool]:
    """{"ossd1": clear?, ...} from the packet's output status: True = the output is ON = its
    zone is clear (an OSSD is 24 V while nothing is in the protective zone)."""
    return {name: (bool(outputs >> b & 1) == active_high) for name, b in bits.items()}


def crop(scan: Scan, a_min: float, a_max: float) -> tuple[float, list[float], list[float]]:
    """The beams between a_min and a_max (rad): (angle of the first, ranges, intensities)."""
    n = len(scan.ranges_m)
    i0 = max(0, math.ceil((a_min - scan.angle_min) / scan.increment - 1e-9))
    i1 = min(n - 1, math.floor((a_max - scan.angle_min) / scan.increment + 1e-9))
    if i1 < i0:
        return scan.angle_min, [], []
    return scan.angle_min + i0 * scan.increment, scan.ranges_m[i0 : i1 + 1], scan.intensities[i0 : i1 + 1]


def range_at(scan: Scan, deg: float, half_width_deg: float = 0.5) -> float:
    """The median range (m) of the beams within +-half_width_deg of `deg` (ROS angle: 0 forward,
    + left); inf when none of them returned. For bench checks (wonsor_dump --at)."""
    a = math.radians(deg)
    w = math.radians(half_width_deg)
    vals = sorted(
        r
        for i, r in enumerate(scan.ranges_m)
        if abs(scan.angle_min + i * scan.increment - a) <= w + 1e-12 and math.isfinite(r)
    )
    if not vals:
        return math.inf
    n = len(vals)
    return vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])


def build_packet(
    *,
    endian: str = ">",
    data_type: int = TYPE_DIST,
    scan_count: int = 0,
    packet_count: int = 0,
    points_360: int = 2160,
    scan_start: int = 270,
    scan_end: int = 1890,
    first_point: int = 270,
    distances_mm: list[int] | None = None,
    signals: list[int] | None = None,
    angles: list[int] | None = None,
    outputs: int = 0,
    inputs: int = 0,
    system_status: int = 0,
    ccw: bool = True,
    speed_hz: float = 30.0,
    ratio: int = 1,
    header_size: int = 48,
    crc_order: str = "big",
) -> bytes:
    """A packet as the manual describes it - for the tests and for wonsor_dump --selftest."""
    d = distances_mm or []
    body = b""
    for i, dist in enumerate(d):
        if data_type == TYPE_DIST:
            body += struct.pack(endian + "H", dist)
        elif data_type == TYPE_DIST_SIGNAL:
            body += struct.pack(endian + "HH", dist, (signals or [0] * len(d))[i])
        else:
            body += struct.pack(endian + "HH", (angles or [])[i], dist)
    size = header_size + len(body) + 4
    speed = (int(round(speed_hz * 60)) & 0x7FFF) | (0x8000 if ccw else 0)
    head = struct.pack(endian + "HHIH", IDENT, 0x0301, size, header_size)
    head += bytes([ratio, data_type])
    head += struct.pack(
        endian + "HHIIHHHHIHHHHI",
        scan_count,
        packet_count,
        0,
        12,
        speed,
        points_360,
        inputs,
        outputs,
        system_status,
        scan_start,
        scan_end,
        first_point,
        len(d),
        0,
    )
    head += b"\x00" * (header_size - len(head))
    crc = zlib.crc32(head + body) & 0xFFFFFFFF
    return head + body + crc.to_bytes(4, crc_order)
