#!/usr/bin/env python3
"""Block 0 and block 2 of a TZBOT route tag (NXP ICODE SLIX, ISO 15693).

The TZBOT reads the tag number from block 0 (00 00 hi lo) and accepts the tag
only when block 2 = CRC-16/MODBUS of the 4 bytes of block 0, high byte first,
then 00 00. Example: 00AC -> block 0 00 00 00 AC, block 2 59 00 00 00.

    python3 tools/tzbot_tag_blocks.py 00AC 15      # these numbers (hex)
    python3 tools/tzbot_tag_blocks.py              # every route tag of agv1_kim.json
"""
import os
import re
import sys


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def blocks(tag_id: int):
    """(block0, block2) as 4-byte bytes objects."""
    b0 = bytes([0, 0, (tag_id >> 8) & 255, tag_id & 255])
    c = crc16_modbus(b0)
    return b0, bytes([c >> 8, c & 255, 0, 0])


def _route_tags():
    h = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flipper_agv_tag", "agv_route_tags.h")
    return [(int(i, 16), n) for i, n in re.findall(r'\{0x([0-9A-Fa-f]{4}), "([^"]+)"\}', open(h).read())]


def main(argv):
    items = [(int(a, 16), "") for a in argv] if argv else _route_tags()
    print(f"{'tag':<6}{'block 0':<14}{'block 2':<14}name")
    for i, name in items:
        b0, b2 = blocks(i)
        print(f"{i:04X}  {b0.hex(' ').upper():<14}{b2.hex(' ').upper():<14}{name}")


if __name__ == "__main__":
    main(sys.argv[1:])
