#!/usr/bin/env python3
"""Check the TZBOT reader on RS485 without starting the AGV software.

    python3 debugging/tzbot_rs485_test.py              # auto port, finds the baud, prints tags
    python3 debugging/tzbot_rs485_test.py /dev/ttyUSB0 38400
    python3 debugging/tzbot_rs485_test.py --poll 10    # Modbus poll mode, slave address 10

Stop the AGV software first (only one program can open the port).
Reader (TZBOT RFID Tool): RS485 Mode, 38400, Broadcast, cycle 10 ms, Save.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import serial  # noqa: E402

from core.tzbot_writer import BAUDS, find_port  # noqa: E402
from drivers.rfid_tzbot_serial import modbus_request, parse_broadcast, parse_modbus  # noqa: E402

args = sys.argv[1:]
poll = None
if "--poll" in args:
    i = args.index("--poll")
    poll = int(args[i + 1])
    del args[i:i + 2]
port = args[0] if args else find_port("auto")
bauds = [int(args[1])] if len(args) > 1 else [38400, 9600, 19200, 57600, 115200]
if not port:
    sys.exit("no USB serial adapter found (ls /dev/ttyUSB*; on Ubuntu with a CH340: sudo apt remove brltty)")


def frames(ser, buf):
    if poll is None:
        return parse_broadcast(buf)
    ser.write(modbus_request(poll))
    time.sleep(0.03)
    buf += ser.read(64)
    r = parse_modbus(buf, poll)
    return [r] if r else []


for b in bauds:
    ser = serial.serial_for_url(port, b, timeout=0.05)
    buf = bytearray()
    t_end = time.time() + 1.5
    got = []
    while time.time() < t_end and not got:
        buf += ser.read(64)
        got = frames(ser, buf)
    if got:
        print(f"reader found on {port} at {b} baud ({'Modbus poll' if poll is not None else 'broadcast'})")
        break
    print(f"{port} @ {b}: nothing")
    ser.close()
else:
    sys.exit("no valid frames at any baud: reader in RS485 Mode + Broadcast? A/B swapped? GND? 24 V?")

n, t0, last = 0, time.time(), None
try:
    while True:
        buf += ser.read(64)
        for st, strength, tag_id, raw in frames(ser, buf):
            n += 1
            # a tag is there while strength > 0 (the STATE byte is not reliable)
            now = (("TAG %04X  strength %2d  state %d" % (tag_id & 0xFFFF, strength, st)) if strength > 0
                   else "no tag   (last %04X)  state %d" % (tag_id & 0xFFFF, st))
            if now != last:
                print(f"{time.time() - t0:7.2f}s  {now}   {raw.hex(' ').upper()}")
                last = now
        if time.time() - t0 > 2 and n and int(time.time() - t0) % 10 == 0 and n % 50 == 0:
            print(f"   {n / (time.time() - t0):.0f} frames/s")
except KeyboardInterrupt:
    print(f"\n{n} frames in {time.time() - t0:.1f} s ({n / max(0.1, time.time() - t0):.0f}/s)")
