"""Wonsor LR-S005 UDP packets (amr_base.wonsor_scan, branch amr-wonsor)."""

import math
import struct

import pytest

from amr_base import wonsor_scan as ws

STEP = 360.0 / 2160  # 0.1667 deg, the LR-S005's angular resolution


def packets(n_total=1621, per_packet=400, start=270, count=7, endian=">", dist=None, **kw):
    """One scan 45..315 deg (points 270..1890 at 1/6 deg) cut into packets."""
    dist = dist or (lambda i: 2000)
    out, first = [], start
    while first <= start + n_total - 1:
        k = min(per_packet, start + n_total - first)
        out.append(
            ws.build_packet(
                endian=endian,
                scan_count=count,
                first_point=first,
                scan_start=start,
                scan_end=start + n_total - 1,
                distances_mm=[dist(first + j) for j in range(k)],
                **kw,
            )
        )
        first += k
    return out


def whole(asm, pk):
    """Feed every packet to one assembler; the scan it finishes."""
    out = [asm.add(ws.parse(b)) for b in pk]
    assert out[-1] is not None
    return out[-1]


@pytest.mark.parametrize("endian", [">", "<"])
def test_a_packet_parses_in_either_byte_order(endian):
    raw = ws.build_packet(endian=endian, distances_mm=[1000, 0, 2500], first_point=300, outputs=0b0101)
    p = ws.parse(raw)
    assert p.endian == endian and p.version == 0x0301 and p.n == 3
    assert p.points == [300, 301, 302] and p.distances_mm == [1000, 0, 2500]
    assert p.outputs == 0b0101 and p.ccw and abs(p.speed_hz - 30.0) < 1e-9
    assert abs(p.step_deg - STEP) < 1e-12 and p.crc_ok


def test_distance_ratio_signal_and_angle_types():
    p = ws.parse(
        ws.build_packet(data_type=ws.TYPE_DIST_SIGNAL, distances_mm=[10, 20], signals=[5, 6], ratio=2)
    )
    assert p.distances_mm == [20, 40] and p.signals == [5, 6]
    p = ws.parse(ws.build_packet(data_type=ws.TYPE_ANGLE_DIST, distances_mm=[10, 20], angles=[900, 905]))
    assert p.points == [900, 905] and p.distances_mm == [10, 20]


def test_crc_either_way_round_and_bad_packets_are_refused():
    assert ws.parse(ws.build_packet(distances_mm=[1], crc_order="little")).crc_ok
    raw = bytearray(ws.build_packet(distances_mm=[1, 2, 3]))
    raw[50] ^= 0xFF
    with pytest.raises(ws.PacketError, match="CRC"):
        ws.parse(bytes(raw))
    assert ws.parse(bytes(raw), check_crc=False).crc_ok is None
    with pytest.raises(ws.PacketError, match="not a Wonsor"):
        ws.parse(b"\x00\x01" + bytes(60))
    with pytest.raises(ws.PacketError, match="short"):
        ws.parse(b"\xfe\xac")
    with pytest.raises(ws.PacketError):
        ws.parse(ws.build_packet(distances_mm=[1, 2, 3])[:-8])  # cut short


def test_the_packets_of_a_scan_become_one_scan_forward_at_zero():
    asm = ws.ScanAssembler()
    # a wall 2 m away everywhere, and 1 m exactly ahead (scanner 180 deg = point 1080)
    pk = packets(dist=lambda i: 1000 if i == 1080 else 2000)
    out = [asm.add(ws.parse(b)) for b in pk]
    assert out[:-1] == [None] * (len(pk) - 1)
    s = out[-1]
    assert s is not None and s.scan_count == 7 and s.missing == 0 and len(s.ranges_m) == 1621
    assert abs(s.angle_min - math.radians(-135)) < 1e-9 and abs(s.increment - math.radians(STEP)) < 1e-12
    ahead = round((0.0 - s.angle_min) / s.increment)
    assert s.ranges_m[ahead] == 1.0 and s.ranges_m[ahead + 1] == 2.0


def test_angle_sign_minus_one_mirrors_left_and_right():
    pk = packets(dist=lambda i: 1000 if i == 1620 else 2000)  # scanner 270 deg
    s = whole(ws.ScanAssembler(angle_sign=1.0), pk)
    m = whole(ws.ScanAssembler(angle_sign=-1.0), pk)
    at = lambda sc: sc.angle_min + sc.ranges_m.index(1.0) * sc.increment  # noqa: E731
    assert abs(at(s) - math.radians(90)) < 1e-9  # +90 deg = left
    assert abs(at(m) - math.radians(-90)) < 1e-9 and m.increment > 0


def test_a_lost_packet_leaves_no_return_and_the_next_scan_flushes_it():
    asm = ws.ScanAssembler()
    pk = packets(count=1)
    for b in pk[:-2] + pk[-1:]:  # one packet in the middle lost: the end point still arrives
        s = asm.add(ws.parse(b))
    assert s is not None and s.missing == 400 and sum(math.isinf(r) for r in s.ranges_m) == 400
    pk2 = packets(count=2)
    assert asm.add(ws.parse(pk2[0])) is None
    s3 = asm.add(ws.parse(packets(count=3)[0]))  # scan 2 never finished: flushed when 3 starts
    assert s3 is not None and s3.scan_count == 2 and s3.missing == 1621 - 400


def test_zero_reading_is_no_return():
    s = whole(ws.ScanAssembler(), packets(dist=lambda i: 0))
    assert all(math.isinf(r) for r in s.ranges_m)


def test_output_bits_map_to_clear_or_off():
    bits = {"ossd1": 0, "ossd2": 1, "ssd": 2}
    assert ws.output_states(0b0111, bits) == {"ossd1": True, "ossd2": True, "ssd": True}
    assert ws.output_states(0b0011, bits) == {"ossd1": True, "ossd2": True, "ssd": False}  # warning
    assert ws.output_states(0b0000, bits)["ossd1"] is False  # protective
    assert ws.output_states(0b0000, bits, active_high=False)["ossd1"] is True


def test_crop_keeps_the_published_window():
    s = whole(ws.ScanAssembler(), packets())
    a0, r, i = ws.crop(s, -1.658, 1.658)
    assert abs(a0 - (-1.658)) <= s.increment and len(r) == len(i)
    assert abs(a0 + (len(r) - 1) * s.increment - 1.658) <= s.increment
    assert ws.crop(s, 2.0, 1.0)[1] == []


def test_range_at_reads_the_beams_around_an_angle():
    s = whole(ws.ScanAssembler(), packets(dist=lambda i: 1500 if 1074 <= i <= 1086 else 4000))
    assert ws.range_at(s, 0.0) == 1.5  # +-0.5 deg around forward: all 1.5 m
    assert ws.range_at(s, 30.0) == 4.0
    assert math.isinf(ws.range_at(s, 170.0))  # outside the scan


def test_speed_field_is_rpm():
    # The real LR-S005 sends ~2010 in the speed field at 33.3 scans/s (bench 2026-12-21):
    # the field is rpm, not 0.01 Hz as the manual says.
    buf = packets(endian="<", speed_hz=33.5)[0]
    assert struct.unpack_from("<H", buf, 24)[0] & 0x7FFF == 2010
    assert abs(ws.parse(buf).speed_hz - 33.5) < 1e-9
