"""wonsor_dump: watch the Wonsor LR-S005's UDP packets on the bench (no ROS; amr.service
stopped, or it holds the port). Prints, once a second: where the packets come from, byte order,
CRC, data type, scan rate, points per scan, the output and input bits, the system status and
the nearest object with its angle in ROS terms (0 = forward, + = left).

    ros2 run amr_base wonsor_dump                  # port 2368, any sender
    ros2 run amr_base wonsor_dump --angle-sign -1  # if a box on the LEFT reads at a minus angle
    ros2 run amr_base wonsor_dump --selftest       # no scanner: parse built packets

Bench tests with the scanner alone (WONSOR_TRIAL.md "Bench test"):

    wonsor_dump --at 0              # distance straight ahead: mean / spread / min / max over
                                    # the last 100 scans (accuracy against a tape measure, noise)
    wonsor_dump --at 0 --at 90      # several angles at once
    wonsor_dump --csv scans.csv     # every scan to a file (angle row first, then one row a scan)
    wonsor_dump --plot              # live picture of the scan, top view (needs matplotlib)

It needs only Python 3 - no ROS - so it also runs on a laptop (macOS, Windows, Linux):
    cd amr_ws/src/amr_base && python3 -m amr_base.wonsor_dump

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


def stats_text(deg: float, values: list[float]) -> str:
    """One line for --at: how many scans returned there, mean, spread (std), min, max in mm."""
    ok = [v for v in values if math.isfinite(v)]
    if not ok:
        return f"at {deg:+.1f} deg: no return in the last {len(values)} scans"
    m = sum(ok) / len(ok)
    sd = (sum((v - m) ** 2 for v in ok) / len(ok)) ** 0.5
    return (
        f"at {deg:+.1f} deg: {1000 * m:.0f} mm mean, +-{1000 * sd:.1f} mm spread (std), "
        f"min {1000 * min(ok):.0f} max {1000 * max(ok):.0f}, {len(ok)}/{len(values)} scans returned"
    )


class _Plot:
    """Live top view: x forward (up the screen), y left; the protective/warning bits in the title."""

    def __init__(self) -> None:
        import matplotlib.pyplot as plt  # noqa: PLC0415 - only for --plot

        self.plt = plt
        plt.ion()
        self.fig, self.ax = plt.subplots(figsize=(7, 7))
        (self.pts,) = self.ax.plot([], [], ".", ms=2)
        self.ax.plot([0], [0], "r^", ms=10)
        self.ax.set_aspect("equal")
        self.ax.grid(True)
        self.ax.set_xlim(-5, 5)
        self.ax.set_ylim(-2, 8)
        self.ax.set_xlabel("left  <-  y [m]  ->  right")
        self.ax.set_ylabel("forward x [m]")
        self.last = 0.0

    def update(self, scan: ws.Scan) -> None:
        if time.monotonic() - self.last < 0.2:
            return
        self.last = time.monotonic()
        xs, ys = [], []
        for i, r in enumerate(scan.ranges_m):
            if math.isfinite(r):
                t = scan.angle_min + i * scan.increment
                xs.append(r * math.cos(t))
                ys.append(r * math.sin(t))
        self.pts.set_data([-y for y in ys], xs)  # screen: left on the left, forward up
        self.ax.set_title(f"scan {scan.scan_count}  outputs 0b{scan.outputs:04b}")
        self.fig.canvas.draw_idle()
        self.plt.pause(0.001)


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
    ap.add_argument(
        "--at",
        type=float,
        action="append",
        metavar="DEG",
        help="report the range at this angle (0 forward, + left): mean/spread over --window scans",
    )
    ap.add_argument("--window", type=int, default=100, help="scans for --at statistics (default 100)")
    ap.add_argument("--csv", help="write every scan to this CSV file")
    ap.add_argument("--plot", action="store_true", help="live top-view plot (matplotlib)")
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
    hist = {d: [] for d in (a.at or [])}
    csv_fh, csv_header = (open(a.csv, "w") if a.csv else None), False
    plot = _Plot() if a.plot else None
    t0, nscans = time.monotonic(), 0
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
            if scan is None:
                continue
            nscans += 1
            for d, h in hist.items():
                h.append(ws.range_at(scan, d))
                del h[: -a.window]
            if csv_fh is not None:
                if not csv_header:
                    angs = [scan.angle_min + i * scan.increment for i in range(len(scan.ranges_m))]
                    csv_fh.write("t,scan,outputs," + ",".join(f"{math.degrees(x):.3f}" for x in angs) + "\n")
                    csv_header = True
                csv_fh.write(
                    f"{time.monotonic() - t0:.3f},{scan.scan_count},{scan.outputs},"
                    + ",".join("" if not math.isfinite(r) else f"{r:.3f}" for r in scan.ranges_m)
                    + "\n"
                )
            if plot is not None:
                plot.update(scan)
            if time.monotonic() - last_print >= 1.0:
                last_print = time.monotonic()
                rate = nscans / max(1e-6, time.monotonic() - t0)
                print(f"[{pkts} packets, {errs} bad, {rate:.1f} scans/s] " + describe(scan))
                for d, h in hist.items():
                    print("    " + stats_text(d, h))
    except KeyboardInterrupt:
        return 0
    finally:
        if csv_fh is not None:
            csv_fh.close()


if __name__ == "__main__":
    sys.exit(main())
