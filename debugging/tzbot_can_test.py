#!/usr/bin/env python3
"""
tzbot_can_test.py - read the TZBOT TZS-RFID-T0030-B RFID reader on CAN, on its own
====================================================================================
Laptop (Mac / Windows / Linux) + CANable USB-CAN adapter (slcan firmware, the
same one as on the AGV).

The reader is a CANopen node: after power-on it sends a heartbeat 0x700+node
with state 7F (PRE-OPERATIONAL) and no data. The script therefore sends one
CANopen NMT "start" (ID 0x000, data 01 <node>) at the start and again whenever
the heartbeat shows the reader is not OPERATIONAL (05). That is the only thing
it sends (--no-start = only listen).

Wiring (reader cable -> CANable):
    red   +24 V      (from a 24 V supply)
    blue  0 V        (supply 0 V, and also to CANable GND)
    brown CAN_H  ->  CANable CAN_H
    pink  CAN_L  ->  CANable CAN_L
    120 ohm across CAN_H - CAN_L (CANable termination switch ON is enough on the bench)

Reader settings (TZBOT RFID Tool): interface CAN, CAN 500k, node 4, Broadcast, 10 ms (or 4 ms), Save.

Install once:
    pip3 install python-can pyserial

Run:
    python3 tzbot_can_test.py                      # finds the CANable, 500k, node 4
    python3 tzbot_can_test.py --port /dev/cu.usbmodem1101      (Mac)   /  --port COM5  (Windows)
    python3 tzbot_can_test.py --node 4 --bitrate 500000 --raw  # also print every TZBOT frame
    python3 tzbot_can_test.py --all                # print every CAN frame on the bus (to see the reader's CAN ID)

CAN data (measured on the bench - the 8-byte layout in the manual is NOT what the
reader sends), CANopen node N (default 4), every cycle once it is OPERATIONAL:
    0x180+N [4]  tag ID, big endian (the last one read; it stays when the tag is gone)
    0x280+N [1]  strength: 0 = no tag, about 0x18 with a tag
    0x380+N [4]  counter, +1 for every new tag detection
AGV tag = low 16 bits of the ID (e.g. 00AC); a tag is under the reader while strength > 0.
"""
import argparse
import sys
import time

try:
    import can
except ImportError:
    sys.exit("python-can is missing:  pip3 install python-can pyserial")

CANABLE_VID, CANABLE_PID = 0x16D0, 0x117E          # CANable / CANable 2 (slcan firmware)


def find_canable():
    try:
        from serial.tools import list_ports
    except ImportError:
        sys.exit("pyserial is missing:  pip3 install pyserial")
    ports = list(list_ports.comports())
    for p in ports:
        if p.vid == CANABLE_VID and p.pid == CANABLE_PID:
            return p.device
    for p in ports:                                    # any USB CDC adapter as a fallback
        if "usbmodem" in p.device or "ACM" in p.device:
            return p.device
    print("CANable not found. Serial ports seen:")
    for p in ports:
        print(f"   {p.device:28s} {p.description}  (VID {p.vid} PID {p.pid})")
    sys.exit("Give the port with --port")


BAD_LINES = [0]


def make_slcan_tolerant():
    """python-can stops with ValueError on one garbled slcan line (e.g. a half
    line already in the adapter when the port opens, or a line cut by USB).
    Drop such a line and carry on."""
    from can.interfaces import slcan
    orig = slcan.slcanBus._recv_internal
    if getattr(orig, "_tolerant", False):
        return

    def _recv_internal(self, timeout):
        try:
            return orig(self, timeout)
        except (ValueError, IndexError):
            BAD_LINES[0] += 1
            return None, False
    _recv_internal._tolerant = True
    slcan.slcanBus._recv_internal = _recv_internal


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="CANable serial port (default: found automatically)")
    ap.add_argument("--bitrate", type=int, default=500_000)
    ap.add_argument("--node", type=int, default=4, help="reader node ID set in the TZBOT tool (default 4)")
    ap.add_argument("--raw", action="store_true", help="print every strength frame")
    ap.add_argument("--all", action="store_true", help="print every CAN frame on the bus")
    ap.add_argument("--changes", action="store_true",
                    help="print a CAN frame only when its data differs from the last frame with the same ID")
    ap.add_argument("--no-start", action="store_true", help="do not send the NMT start (only listen)")
    ap.add_argument("--interface", default="slcan", help=argparse.SUPPRESS)   # "virtual" for testing
    a = ap.parse_args()

    def open_bus():
        if a.interface == "slcan":
            make_slcan_tolerant()
            p = a.port or find_canable()
            return p, can.interface.Bus(interface="slcan", channel=p, bitrate=a.bitrate, ttyBaudrate=3_000_000)
        p = a.port or "test"
        return p, can.interface.Bus(interface=a.interface, channel=p)

    port, bus = open_bus()
    reopens = 0
    ID_ID, ID_STR, ID_CNT = 0x180 + a.node, 0x280 + a.node, 0x380 + a.node
    print(f"Listening on {port} @ {a.bitrate // 1000} kbit/s for the TZBOT (node {a.node}). Ctrl+C to stop.")
    print("Put a tag under the reader (ISO15693 / ICODE SLIX), about 2-4 cm away.\n")

    HB_STATES = {0x00: "BOOT-UP", 0x04: "STOPPED", 0x05: "OPERATIONAL", 0x7F: "PRE-OPERATIONAL"}
    hb_id = 0x700 + a.node
    hb_state, start_t = None, 0.0

    def nmt_start(why):
        nonlocal start_t
        if a.no_start:
            return
        start_t = time.time()
        bus.send(can.Message(arbitration_id=0x000, data=[0x01, a.node], is_extended_id=False))
        print(f"-> sent NMT start to node {a.node} ({why})")

    nmt_start("at start")
    found = None
    last_id = count = None
    prev_strength, fresh = 0, False         # fresh = an ID frame came since the tag (re)appeared
    last_data = {}
    n_tz = n_all = 0
    t_info = time.time()
    cur = None                                  # [tag, frames, first_t, last_t, best_strength, id]
    try:
        while True:
            try:
                m = bus.recv(0.2)
            except can.CanOperationError as e:
                # The serial port to the CANable failed: USB reset / cable / power,
                # or another program has the port open. Say why and open it again.
                cause = e.__cause__ or e
                reopens += 1
                print(f"!! CANable read error: {cause}")
                print("   (another program using the CANable? USB cable / hub? CANable reset when the reader "
                      "powers up? - reopening in 1 s)")
                try:
                    bus.shutdown()
                except Exception:
                    pass
                time.sleep(1.0)
                while True:
                    try:
                        port, bus = open_bus()
                        break
                    except (can.CanError, OSError, SystemExit) as e2:
                        print(f"   cannot open the CANable yet ({e2}) - retrying in 2 s")
                        time.sleep(2.0)
                print(f"   reopened {port} (reopen #{reopens})")
                hb_state = None
                nmt_start("after reopening")
                continue
            now = time.time()
            if cur and now - cur[3] > 0.3:      # tag gone for 0.3 s -> pass summary
                print(f"      {cur[0]} gone: {cur[1]} frames in {cur[3] - cur[2]:.2f} s, best strength {cur[4]}")
                cur = None
            if now - t_info >= 5:
                dt = now - t_info
                if BAD_LINES[0]:
                    print(f"   ... {BAD_LINES[0]} garbled line(s) from the CANable skipped")
                    BAD_LINES[0] = 0
                if found is not None:
                    print(f"   ... {n_tz / dt:.0f} TZBOT frames/s, {n_all / dt:.0f} CAN frames/s on the bus"
                          + ("" if cur else f"  (no tag; last ID {'%04X' % (last_id & 0xFFFF) if last_id is not None else '-'})"))
                elif hb_state == 0x05:
                    print(f"   ... reader is OPERATIONAL but sends nothing on 0x{ID_ID:03X}/0x{ID_STR:03X} - "
                          "Broadcast mode? run with --all")
                elif n_all:
                    print(f"   ... {n_all / dt:.0f} CAN frames/s but none from the TZBOT yet "
                          f"(node {a.node}? run with --all to see the IDs)")
                else:
                    print("   ... no CAN frames at all: 24 V on the reader? CAN_H/CAN_L swapped? 120 ohm? "
                          "reader set to CAN 500k + Broadcast?")
                n_tz = n_all = 0
                t_info = now
            if m is None or m.is_error_frame:
                continue
            n_all += 1
            data = bytes(m.data)
            if m.arbitration_id == hb_id and len(data) >= 1:          # reader heartbeat
                st = data[0] & 0x7F
                if st != hb_state:
                    hb_state = st
                    print(f"reader heartbeat 0x{hb_id:03X}: {HB_STATES.get(st, hex(st))}")
                if st != 0x05 and now - start_t > 1.0:
                    nmt_start(f"reader is {HB_STATES.get(st, hex(st))}")
                if not a.all:
                    continue
            if a.all:
                print(f"   0x{m.arbitration_id:03X}  [{len(data)}]  {data.hex(' ').upper()}")
            elif a.changes and m.arbitration_id != hb_id and last_data.get(m.arbitration_id) != data:
                old = last_data.get(m.arbitration_id)
                last_data[m.arbitration_id] = data
                print(f"   {time.strftime('%H:%M:%S')}  0x{m.arbitration_id:03X}  [{len(data)}]  "
                      f"{data.hex(' ').upper():24s}" + ("" if old is None else f"  (was {old.hex(' ').upper()})"))
            cid = m.arbitration_id
            if cid not in (ID_ID, ID_STR, ID_CNT):
                continue
            if found is None:
                found = True
                print(f"TZBOT data on 0x{ID_ID:03X} (tag ID) / 0x{ID_STR:03X} (strength) / 0x{ID_CNT:03X} (counter)\n")
            n_tz += 1
            if cid == ID_ID:
                if len(data) >= 4:
                    last_id = int.from_bytes(data[:4], "big")
                    fresh = True
                continue
            if cid == ID_CNT:
                if len(data) >= 4:
                    c = int.from_bytes(data[:4], "big")
                    if count is not None and c != count:
                        fresh = False           # new tag: wait for its ID frame
                        if not a.changes:
                            print(f"      new tag detection #{c}")
                    count = c
                continue
            strength = data[0] if data else 0
            if strength > 0 and prev_strength == 0:
                fresh = False                   # the first strength of a new tag can come before its ID
            prev_strength = strength
            if strength > 0 and not fresh:
                continue
            if a.raw:
                print(f"   strength {strength:2d}  last ID {last_id}")
            if strength == 0 or last_id is None:
                continue
            tag = "%04X" % (last_id & 0xFFFF)
            if cur and cur[0] == tag:
                cur[1] += 1
                cur[3] = now
                cur[4] = max(cur[4], strength)
            else:
                cur = [tag, 1, now, now, strength, last_id]
                print(f"TAG {tag}   (ID {last_id} = 0x{last_id:08X}, strength {strength})   {time.strftime('%H:%M:%S')}")
    except KeyboardInterrupt:
        print()
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main()
