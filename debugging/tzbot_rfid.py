"""
tzbot_rfid.py — watch the TZBOT TZS-RFID-T0030-B on the CAN bus (stand-alone)
==============================================================================
Listens on the CANable (500 kbit/s) and prints the reader's CAN ID, every tag
that comes under it (AGV tag = low 16 bits, e.g. 00AC) with the strength, and
how many frames each pass had. Only listens - sends nothing.

    sudo systemctl stop agv-controller.service       # it holds the CANable
    python3 debugging/tzbot_rfid.py                  # node from the profile (rfid.TZBOT_NODE)
    python3 debugging/tzbot_rfid.py --node 4 --bitrate 500000
    sudo systemctl start agv-controller.service
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import can

import config
from drivers.can_mgs1600 import _find_canable_port
from drivers.rfid_tzbot import candidate_ids, is_tzbot_payload, parse_frame, tag_string


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--node", type=int, default=config.RFID_TZBOT_NODE)
    ap.add_argument("--bitrate", type=int, default=500_000)
    a = ap.parse_args()
    ch = _find_canable_port()
    if ch is None:
        sys.exit("CANable not found (is the controller still running? sudo systemctl stop agv-controller.service)")
    bus = can.interface.Bus(channel=ch, interface="slcan", bitrate=a.bitrate, ttyBaudrate=3_000_000)
    ids = candidate_ids(a.node, config.RFID_TZBOT_CAN_ID) - {config.SENSOR_COB_ID}
    print(f"Listening on {ch} @ {a.bitrate // 1000}k for the TZBOT (node {a.node}). Ctrl+C to stop.")
    found, frames, t_last_info = None, 0, time.time()
    cur = None                           # [tag, frames, first_t, last_t, best]
    try:
        while True:
            m = bus.recv(0.5)
            now = time.time()
            if cur and now - cur[3] > 0.3:
                print(f"  {cur[0]} passed: {cur[1]} frames in {cur[3] - cur[2]:.2f} s, best strength {cur[4]}/28")
                cur = None
            if now - t_last_info > 5:
                t_last_info = now
                print(f"  ... {frames} TZBOT frames in the last 5 s" if found else
                      "  ... no TZBOT frame yet (24 V? CAN_H brown / CAN_L pink? CAN 500k, Broadcast mode?)")
                frames = 0
            if m is None or m.arbitration_id not in ids or not is_tzbot_payload(m.data):
                continue
            if found is None:
                found = m.arbitration_id
                print(f"TZBOT found on CAN ID 0x{found:03X} ({found}) - put \"TZBOT_CAN_ID\": {found} in the profile")
            if m.arbitration_id != found:
                continue
            frames += 1
            no, strength, part = parse_frame(m.data)
            if no != 1 or strength == 0:
                continue
            tag = tag_string(part)
            if cur and cur[0] == tag:
                cur[1] += 1; cur[3] = now; cur[4] = max(cur[4], strength)
            else:
                cur = [tag, 1, now, now, strength]
                print(f"TAG {tag}  (ID {part}, strength {strength}/28)")
    except KeyboardInterrupt:
        pass
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main()
