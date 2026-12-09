"""
find_can_node.py — find the CAN bitrate and CAN ID of a new CAN device
=======================================================================
For a device whose settings you do not know (e.g. the TZBOT TZS-RFID-T0030-B
RFID reader, without its RFIDToolCom software). The script only LISTENS: it
opens the CANable at each bitrate in turn, collects every frame for a few
seconds and prints which CAN IDs it saw. The bitrate that shows frames is the
device's bitrate; the IDs are its CAN IDs.

Safest on the bench: reader + CANable only, 24 V to the reader, CAN_H/CAN_L
to the CANable, 120 ohm across CAN_H-CAN_L (CANable termination ON).
On the AGV: stop the controller first (it holds the CANable) and keep the AGV
still - wrong bitrates disturb the bus while they are being tried.

    sudo systemctl stop agv-controller.service
    python3 debugging/find_can_node.py                 # tries 125k 250k 500k 1M
    python3 debugging/find_can_node.py --bitrate 500000 --seconds 30
    sudo systemctl start agv-controller.service

While it listens: move a tag in and out under the reader (many readers only
send when they see a tag).
"""
import argparse
import os
import sys
import time
from collections import OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import can
import serial.tools.list_ports as list_ports

BITRATES = [125_000, 250_000, 500_000, 1_000_000]
KNOWN = {0x186: "MGS1600 (node 6)"}


def find_canable(vid=0x16D0, pid=0x117E):
    for port in list_ports.comports():
        if port.vid == vid and port.pid == pid:
            return port.device
    return None


def guess(cid):
    if cid in KNOWN:
        return KNOWN[cid]
    if 0x181 <= cid <= 0x1FF:
        return f"CANopen TPDO1 -> node {cid - 0x180}"
    if 0x281 <= cid <= 0x2FF:
        return f"CANopen TPDO2 -> node {cid - 0x280}"
    if 0x701 <= cid <= 0x77F:
        return f"CANopen heartbeat -> node {cid - 0x700}"
    if 0x581 <= cid <= 0x5FF:
        return f"CANopen SDO reply -> node {cid - 0x580}"
    return "own protocol (this number is the CAN ID)"


def listen(channel, bitrate, seconds):
    seen = OrderedDict()            # id -> [count, last data, extended]
    bus = can.interface.Bus(channel=channel, interface="slcan",
                            bitrate=bitrate, ttyBaudrate=3_000_000)
    try:
        t_end = time.monotonic() + seconds
        while time.monotonic() < t_end:
            msg = bus.recv(timeout=0.2)
            if msg is None or msg.is_error_frame:
                continue
            s = seen.setdefault(msg.arbitration_id, [0, b"", msg.is_extended_id])
            s[0] += 1
            s[1] = bytes(msg.data)
    finally:
        bus.shutdown()
    return seen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bitrate", type=int, help="only this bitrate (e.g. 500000)")
    ap.add_argument("--seconds", type=float, default=8.0, help="listen time per bitrate (default 8)")
    a = ap.parse_args()

    channel = find_canable()
    if channel is None:
        sys.exit("CANable not found. Plug it in (and stop agv-controller.service, it holds the port).")
    print(f"CANable on {channel}. Only listening - nothing is sent.\n")

    found = {}
    for br in ([a.bitrate] if a.bitrate else BITRATES):
        print(f"--- {br // 1000} kbit/s: listening {a.seconds:.0f} s - move a tag in and out under the reader now")
        try:
            seen = listen(channel, br, a.seconds)
        except Exception as e:                              # noqa: BLE001
            print(f"    could not open the CANable: {e}")
            continue
        if not seen:
            print("    nothing")
            continue
        found[br] = seen
        for cid, (n, data, ext) in seen.items():
            print(f"    ID 0x{cid:0{8 if ext else 3}X}  {n:5d} frames  last: {data.hex(' ').upper():23s}  {guess(cid)}")

    print()
    if not found:
        print("No frames at any bitrate. Check: 24 V on the reader, CAN_H/CAN_L not swapped,")
        print("120 ohm termination, and hold a tag under the reader while it listens.")
        return
    best = max(found, key=lambda b: sum(v[0] for v in found[b].values()))
    print(f"=> The reader talks at {best // 1000} kbit/s. Send Claude the lines above "
          f"(IDs and data with and without a tag).")
    if best != 500_000:
        print("   Your AGV bus runs at 500 kbit/s (MGS1600): the reader must be set to 500 kbit/s "
              "(RFIDToolCom / the seller) before it goes on that bus.")


if __name__ == "__main__":
    main()
