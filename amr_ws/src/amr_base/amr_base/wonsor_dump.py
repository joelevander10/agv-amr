"""wonsor_dump: watch the Wonsor LR-S005's UDP packets on the bench (no ROS; amr.service
stopped, or it holds the port). Prints, once a second: where the packets come from, byte order,
CRC, data type, scan rate, points per scan, the output and input bits, the system status and
the nearest object with its angle in ROS terms (0 = forward, + = left).

    ros2 run amr_base wonsor_dump                  # port 2368, any sender
    ros2 run amr_base wonsor_dump --angle-sign -1  # if a box on the LEFT reads at a minus angle
    ros2 run amr_base wonsor_dump --selftest       # no scanner: parse built packets

Use it to find which output bit is which (ossd1_bit / ossd2_bit / ssd_bit in
wonsor.amr-qr-01.yaml): put a box in the warning zone, then in the protective zone, and watch
which bits drop from 1 to 0.
"""

from __future__ import annotations

import argparse
import math
import socket
import sys
import time

from amr_base import wonsor_scan as ws


def describe(scan: ws.Scan) -> str:
    best = min(
        ((r, scan.angle_min + i * scan.increment) for i, r in enumerate(scan.ranges_m) if math.isfinite(r)),
        default=None,
    )
    near = f"nearest {best[0]:.3f} m at {math.degrees(best[1]):+.1f} deg" if best else "no return"
    return (
        f"scan {scan.scan_count}: {len(scan.ranges_m)} beams {math.degrees(scan.angle_min):+.1f}.."
        f"{math.degrees(scan.angle_min + (len(scan.ranges_m) - 1) * scan.increment):+.1f} deg, "
        f"{scan.missing} missing, {scan.speed_hz:.1f} Hz | outputs 0b{scan.outputs:04b} "
        f"inputs 0b{scan.inputs:04b} status 0x{scan.system_status:08x} | {near}"
    )


def selftest() -> int:
    asm = ws.ScanAssembler()
    for first in range(270, 1891, 400):
        n = min(400, 1891 - first)
        d = [1000 if first + k == 1620 else 3000 for k in range(n)]
        s = asm.add(ws.parse(ws.build_packet(first_point=first, distances_mm=d, outputs=0b0111)))
    print(describe(s))  # the 1 m object must read at +90 deg (left)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=2368)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--angle-sign", type=float, default=1.0)
    ap.add_argument("--no-crc", action="store_true", help="accept packets whose CRC32 does not match")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((a.bind, a.port))
    except OSError as e:
        print(f"cannot listen on UDP {a.port}: {e} (stop amr.service first)", file=sys.stderr)
        return 1
    s.settimeout(1.0)
    asm = ws.ScanAssembler(a.angle_sign)
    print(f"listening on UDP {a.bind}:{a.port} - Ctrl-C to stop")
    last_print, pkts, errs, first = 0.0, 0, 0, None
    try:
        while True:
            try:
                buf, src = s.recvfrom(65535)
            except TimeoutError:
                print("... nothing received (cable? this PC on the scanner's subnet? its data port?)")
                continue
            pkts += 1
            try:
                p = ws.parse(buf, not a.no_crc)
            except ws.PacketError as e:
                errs += 1
                print(f"{src[0]}: bad packet ({e}); first bytes {buf[:16].hex()}")
                continue
            if first is None:
                first = p
                print(
                    f"from {src[0]}:{src[1]}: byte order {'big' if p.endian == '>' else 'little'}-endian, "
                    f"protocol 0x{p.version:04x}, header {p.header_size} B, data type 0x{p.data_type:02x}, "
                    f"{p.points_360} points/360 ({p.step_deg:.3f} deg), "
                    f"scan points {p.scan_start}..{p.scan_end}, "
                    f"{'CCW' if p.ccw else 'CW'}, CRC {'ok' if p.crc_ok else 'not checked'}"
                )
            scan = asm.add(p)
            if scan is not None and time.monotonic() - last_print >= 1.0:
                last_print = time.monotonic()
                print(f"[{pkts} packets, {errs} bad] " + describe(scan))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
