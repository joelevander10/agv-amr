"""wonsor_node: the Wonsor LR-S005 safety laser scanner as /scan and /output_paths (trial,
branch amr-wonsor, 2026-12-17). Stands in for sick_safetyscanners2 (the nanoScan3 driver):

  /scan          sensor_msgs/LaserScan in laser_frame, 0 = forward, + = left, one per
                 revolution (wonsor_scan.ScanAssembler puts the UDP packets together)
  /output_paths  sick_safetyscanners2_interfaces/OutputPaths built from the packet's output
                 status bits, in the order of `paths` - so the mux and the route executor read
                 the Wonsor's fields exactly as they read the nanoScan3's
                 (scanner_fields.<profile>.yaml: path 0 = warning, path 1 = protective)

The scanner's OSSDs remain the safety function: they must cut the drives in hardware. These
topics only let the software slow down for the warning field (SSD) and explain a stop.

The packet does not say which output bit is which output: `ossd1_bit`, `ossd2_bit` and
`ssd_bit` map them. Find them with `ros2 run amr_base wonsor_dump` (service stopped): put a box
in the warning zone, then in the protective zone, and watch which bits drop.

Nothing arriving for `stale_s` is logged (and the localisation monitor's scan age catches it);
the node never exits on a quiet or unplugged scanner, it keeps listening.
"""

from __future__ import annotations

import math
import socket
import threading
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

from amr_base import wonsor_scan as ws

try:  # the nanoScan3 driver's message, so the field consumers need no change
    from sick_safetyscanners2_interfaces.msg import OutputPaths
except ImportError:  # pragma: no cover - only without the SICK packages installed
    OutputPaths = None

BITS = ws.BITS
output_states, crop = ws.output_states, ws.crop


class WonsorNode(Node):
    def __init__(self) -> None:
        super().__init__("wonsor_lidar")
        dp = self.declare_parameter
        dp("sensor_ip", "192.168.1.100")  # "" = accept packets from any address
        dp("bind_ip", "0.0.0.0")
        dp("port", 2368)
        dp("frame_id", "laser_frame")
        dp("angle_sign", 1.0)
        dp("angle_offset_deg", 0.0)
        dp("angle_min", -1.658)  # published window (rad): the front, as the nanoScan3's
        dp("angle_max", 1.658)
        dp("range_min", 0.05)
        dp("range_max", 25.0)
        dp("check_crc", True)
        dp("ossd1_bit", 0)
        dp("ossd2_bit", 1)
        dp("ssd_bit", 2)
        dp("output_active_high", True)
        dp("paths", ["ssd", "ossd1"])  # /output_paths status order (scanner_fields path index)
        dp("stale_s", 1.0)
        p = self.get_parameter
        self.sensor_ip = str(p("sensor_ip").value or "")
        self.frame_id = str(p("frame_id").value)
        self.a_min, self.a_max = float(p("angle_min").value), float(p("angle_max").value)
        self.r_min, self.r_max = float(p("range_min").value), float(p("range_max").value)
        self.check_crc = bool(p("check_crc").value)
        self.bits = {n: int(p(f"{n}_bit").value) for n in BITS}
        self.active_high = bool(p("output_active_high").value)
        self.paths = [str(x) for x in p("paths").value]
        bad = [x for x in self.paths if x not in BITS]
        if bad:
            raise ValueError(f"paths may name only {BITS}, got {bad}")
        self.stale_s = float(p("stale_s").value)
        self.asm = ws.ScanAssembler(float(p("angle_sign").value), float(p("angle_offset_deg").value))
        self.pub_scan = self.create_publisher(LaserScan, "/scan", qos_profile_sensor_data)
        self.pub_paths = (
            self.create_publisher(OutputPaths, "/output_paths", qos_profile_sensor_data)
            if OutputPaths
            else None
        )
        if self.pub_paths is None:
            self.get_logger().error(
                "sick_safetyscanners2_interfaces missing: no /output_paths - "
                "fields unknown, AUTO stays stopped"
            )
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        self.sock.bind((str(p("bind_ip").value), int(p("port").value)))
        self.sock.settimeout(0.2)
        self.last_rx = 0.0
        self.errors = 0
        self.last_status = 0
        self.last_outputs: int | None = None
        self.scans = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._thread.start()
        self.create_timer(1.0, self._watch)
        self.get_logger().info(
            f"listening on UDP {p('bind_ip').value}:{p('port').value} for the Wonsor LR-S005"
            f"{' at ' + self.sensor_ip if self.sensor_ip else ''}; "
            f"output bits {self.bits}, paths {self.paths}"
        )

    def _rx_loop(self) -> None:
        while not self._stop.is_set():
            try:
                buf, (src, _port) = self.sock.recvfrom(65535)
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                time.sleep(0.2)
                continue
            if self.sensor_ip and src != self.sensor_ip:
                continue
            try:
                pkt = ws.parse(buf, self.check_crc)
            except ws.PacketError as e:
                self.errors += 1
                if self.errors in (1, 10, 100) or self.errors % 1000 == 0:
                    self.get_logger().warning(f"bad packet from {src} ({self.errors} so far): {e}")
                continue
            self.last_rx = time.monotonic()
            scan = self.asm.add(pkt)
            if scan is not None:
                self._publish(scan)

    def _publish(self, scan: ws.Scan) -> None:
        stamp = self.get_clock().now().to_msg()
        a0, ranges, inten = crop(scan, self.a_min, self.a_max)
        m = LaserScan()
        m.header.stamp, m.header.frame_id = stamp, self.frame_id
        m.angle_min = a0
        m.angle_increment = scan.increment
        m.angle_max = a0 + max(0, len(ranges) - 1) * scan.increment
        period = 1.0 / scan.speed_hz if scan.speed_hz > 0 else 0.0333
        m.scan_time = period
        m.time_increment = period * scan.increment / (2 * math.pi)
        m.range_min, m.range_max = self.r_min, self.r_max
        m.ranges = [r if self.r_min <= r <= self.r_max else math.inf for r in ranges]
        m.intensities = inten
        self.pub_scan.publish(m)
        self.scans += 1
        st = output_states(scan.outputs, self.bits, self.active_high)
        if self.pub_paths is not None:
            o = OutputPaths()
            if hasattr(o, "header"):
                o.header.stamp, o.header.frame_id = stamp, self.frame_id
            o.status = [st[x] for x in self.paths]
            valid = scan.system_status == 0
            if hasattr(o, "is_safe"):
                o.is_safe = [x.startswith("ossd") for x in self.paths]
            if hasattr(o, "is_valid"):
                o.is_valid = [valid] * len(self.paths)
            self.pub_paths.publish(o)
        if scan.outputs != self.last_outputs:
            self.last_outputs = scan.outputs
            self.get_logger().info(
                f"outputs 0b{scan.outputs:04b}: "
                + ", ".join(f"{k} {'clear' if v else 'OFF'}" for k, v in st.items())
            )
        if scan.system_status != self.last_status:
            self.last_status = scan.system_status
            if scan.system_status:
                self.get_logger().error(
                    f"scanner system status 0x{scan.system_status:08x} (0 = normal; see the manual §6)"
                )
            else:
                self.get_logger().info("scanner system status normal")

    def _watch(self) -> None:
        if self.last_rx == 0.0 or time.monotonic() - self.last_rx > self.stale_s:
            self.get_logger().warning(
                "no packets from the Wonsor scanner"
                + (f" at {self.sensor_ip}" if self.sensor_ip else "")
                + ": cable, IP (this PC must be on its subnet), or its data port",
                throttle_duration_sec=10.0,
            )

    def destroy_node(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = WonsorNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            node.destroy_node()
        except Exception:  # noqa: BLE001
            pass
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
