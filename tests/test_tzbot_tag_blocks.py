"""Block 2 of a TZBOT tag = CRC-16/MODBUS of block 0 (values read from real tags)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from tzbot_tag_blocks import blocks  # noqa: E402

REAL = {0xAA: "5B80", 0xAB: "9B41", 0xAC: "5900", 0xAD: "99C1",
        0x14: "2B00", 0x15: "EBC1", 0xBB: "5740", 0xCC: "7100"}


def test_block2_matches_real_tags():
    for tag, b2 in REAL.items():
        b0, block2 = blocks(tag)
        assert b0 == bytes([0, 0, 0, tag])
        assert block2 == bytes.fromhex(b2 + "0000"), hex(tag)
