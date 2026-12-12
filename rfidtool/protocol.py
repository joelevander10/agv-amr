"""
TZBOT TZS-RFID-T0030-B serial protocol (RS232 / RS485 configuration port).

A straight port of the vendor's Windows tool "RFIDToolCom V2.2 2021.07.16"
(PyInstaller + PyQt5, decompiled). Frames are sent and answered exactly the
way that tool does it, including its fixed filler bytes - nothing invented.

Host -> reader
    read parameters   AA 55 04 00 00 01 AB                              (7 bytes)
    save parameters   AA 54 11 00 00 | 01 02 IF 485ID CANH CANL B485 B232 BCAN MODE CYC 0C 0D 0E AC   (20)
    write tag ID      AA 51 0B 00 00 | D1 D2 D3 D4 D5 D6 D7 D8 AC        (14)
                      D1..D4 = ID bits 31..0 (D1 highest), D5..D8 = ID bits 63..32
Reader -> host
    parameters        AA 55 11 01 00 | 14 data bytes                    (19)
                      data[2] interface 0 CAN / 1 RS485 / 2 RS232, data[3] RS485 node,
                      data[4..5] CAN node (big endian), data[6] RS485 baud index,
                      data[7] RS232 baud index, data[8] CAN baud index,
                      data[9] work mode 0 broadcast / 1 poll / 2 trigger once,
                      data[10] broadcast cycle index
    saved / written   AA 52 04 01 00 xx xx                              (7)
    tag (heartbeat)   AA 53 29 01 NODE | STATE STRENGTH D1..D8 | AE      (16)
                      STATE 1 = tag detected, 0 = none (the manual says the
                      opposite, but RFIDToolCom treats a non-zero byte as
                      "Detected" and the real reader sends 1 with a tag under it,
                      0 with none); STRENGTH 0..28 (0 = no tag); D1..D8 keep the
                      last ID read or written when no tag is there;
                      tag ID = D1<<24 | D2<<16 | D3<<8 | D4 (manual p. 9-10)
The Windows tool resends a command every 100 ms until its answer arrives.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

BAUD_RATES = [9600, 19200, 38400, 115200]           # RS232 / RS485 lists (index = value sent)
CAN_RATES = ["125k", "250k", "500k", "1000k"]
CYCLES_MS = [4, 10, 20, 40, 100]
INTERFACES = ["CAN", "RS485", "RS232"]
WORK_MODES = ["Broadcast", "Poll", "Trigger once"]

CMD_READ = bytes([0xAA, 0x55, 0x04, 0x00, 0x00, 0x01, 0xAB])

HDR_PARAMS = bytes([0xAA, 0x55, 0x11, 0x01, 0x00])
HDR_ACK = bytes([0xAA, 0x52, 0x04, 0x01, 0x00])
HDR_TAG = bytes([0xAA, 0x53, 0x29, 0x01])           # 5th byte = node (the tool expects 0)
LEN_PARAMS, LEN_ACK, LEN_TAG = 19, 7, 16


def cmd_save(p: dict) -> bytes:
    """p: interface, rs485_id, can_id, rs485_baud, rs232_baud, can_baud, work_mode, cycle (all indexes/ints)."""
    can_id = int(p["can_id"])
    body = [1, 2,
            int(p["interface"]), int(p["rs485_id"]) & 0xFF,
            (can_id >> 8) & 0xFF, can_id & 0xFF,
            int(p["rs485_baud"]), int(p["rs232_baud"]), int(p["can_baud"]),
            int(p["work_mode"]), int(p["cycle"]),
            12, 13, 14, 172]
    return bytes([0xAA, 0x54, 0x11, 0x00, 0x00] + body)


def cmd_set_id(tag_id: int) -> bytes:
    v = int(tag_id)
    body = [(v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255,
            (v >> 56) & 255, (v >> 48) & 255, (v >> 40) & 255, (v >> 32) & 255, 172]
    return bytes([0xAA, 0x51, 0x0B, 0x00, 0x00] + body)


def parse_params(fr: bytes) -> dict:
    d = fr[5:19]
    return {"interface": d[2], "rs485_id": d[3], "can_id": d[4] * 256 + d[5],
            "rs485_baud": d[6], "rs232_baud": d[7], "can_baud": d[8],
            "work_mode": d[9], "cycle": d[10], "raw": d.hex(" ").upper()}


def parse_tag(fr: bytes) -> dict:
    data = fr[7:15]
    tid = (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]
    return {"node": fr[4], "detected": fr[5] != 0, "state": fr[5],
            "strength": fr[6], "strength_pct": round(min(fr[6], 28) * 100 / 28),
            "id": tid, "id_hex": "%08X" % tid, "data": data.hex(" ").upper()}


class Parser:
    """Byte-stream reassembler for the three reply frames."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> List[Tuple[str, bytes]]:
        self.buf += data
        if len(self.buf) > 4096:
            del self.buf[:-64]
        out: List[Tuple[str, bytes]] = []
        while True:
            i = self.buf.find(0xAA)
            if i < 0:
                self.buf.clear()
                return out
            if i:
                del self.buf[:i]
            if len(self.buf) < 5:
                return out
            kind: Optional[str] = None
            n = 0
            if self.buf[:5] == HDR_PARAMS:
                kind, n = "params", LEN_PARAMS
            elif self.buf[:5] == HDR_ACK:
                kind, n = "ack", LEN_ACK
            elif self.buf[:4] == HDR_TAG:
                kind, n = "tag", LEN_TAG
            if kind is None:
                del self.buf[:1]
                continue
            if len(self.buf) < n:
                return out
            fr = bytes(self.buf[:n])
            if kind == "tag" and fr[15] != 0xAE:      # bad end byte: resync
                del self.buf[:1]
                continue
            del self.buf[:n]
            out.append((kind, fr))
