"""
core/tzbot_writer.py — write a tag ID with the TZBOT reader from the AGV
=========================================================================
Writing is not possible over CAN, only over the reader's serial line (the
same command as RFIDToolCom / the TZBOT RFID Tool). The reader keeps its serial
port working whatever interface is selected, so on the AGV it stays on CAN for
reading and a USB-RS232 (or RS485) adapter on its serial wires is used to write:

    RS232: white = reader TX -> adapter RX, grey = reader RX <- adapter TX, blue = GND
    RS485: yellow = A, green = B, blue = GND

Profile: rfid.TZBOT_SERIAL_PORT ("auto" = the first USB serial port that is not
the CANable; or e.g. /dev/serial/by-id/usb-FTDI_...), rfid.TZBOT_SERIAL_BAUD
(the reader's RS232/RS485 baud, tried first). The TZBOT manual: serial default
9600 baud, RS485 only 9600 / 19200 / 38400. So when the reader does not answer
at that baud, write_id_any_baud() tries the other usual rates and remembers the
one that answered for that port (until the AGV software restarts).

Set ID frame (RFIDToolCom V2.2):  AA 51 0B 00 00  D1 D2 D3 D4 D5 D6 D7 D8  AC
  D1..D4 = ID bits 31..0 (big endian), D5..D8 = bits 63..32. The reader answers
  AA 52 04 01 00 xx xx; the command is sent again every 100 ms until then
  (as the Windows tool does). The new ID is reported (CAN 0x180+node) only when
  the reader reads the tag again - after the tag has left the field and come back.
"""

import time

CANABLE_VID, CANABLE_PID = 0x16D0, 0x117E
ACK = bytes([0xAA, 0x52, 0x04, 0x01, 0x00])


BAUDS = (9600, 19200, 38400, 57600, 115200)
_answered_baud = {}          # port -> baud the reader answered at


class WriteError(Exception):
    pass


def set_id_frame(tag_id: int) -> bytes:
    v = int(tag_id)
    if not 0 <= v < 2 ** 64:
        raise WriteError("ID must be 0 ... 2^64-1")
    body = [(v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255,
            (v >> 56) & 255, (v >> 48) & 255, (v >> 40) & 255, (v >> 32) & 255, 0xAC]
    return bytes([0xAA, 0x51, 0x0B, 0x00, 0x00] + body)


def find_port(setting: str = "auto"):
    """The serial port to the reader: the setting itself, or with "auto" the
    first USB serial adapter that is not the CANable. None if there is none."""
    if setting and setting.lower() != "auto":
        return setting
    from serial.tools import list_ports
    ports = [p for p in list_ports.comports()
             if not (p.vid == CANABLE_VID and p.pid == CANABLE_PID)
             and (p.vid is not None or "USB" in p.device or "usb" in p.device)]
    ports.sort(key=lambda p: (0 if "ttyUSB" in p.device or "usbserial" in p.device else 1, p.device))
    return ports[0].device if ports else None


def list_ports_info():
    try:
        from serial.tools import list_ports
        return [{"device": p.device, "description": p.description,
                 "canable": p.vid == CANABLE_VID and p.pid == CANABLE_PID} for p in list_ports.comports()]
    except Exception:
        return []


def write_id(port: str, baud: int, tag_id: int, timeout: float = 3.0, serial_factory=None) -> dict:
    """Send the Set ID command until the reader acknowledges it. Blocking
    (call it from a worker thread). Returns {"ok": True, "tries": n, "ms": t}."""
    if serial_factory is None:
        import serial
        serial_factory = lambda: serial.serial_for_url(port, int(baud), timeout=0.02)
    frame = set_id_frame(tag_id)
    try:
        ser = serial_factory()
    except Exception as e:
        raise WriteError(f"cannot open {port}: {e}")
    t0 = time.monotonic()
    tries = 0
    buf = bytearray()
    try:
        ser.reset_input_buffer()
        while time.monotonic() - t0 < timeout:
            ser.write(frame)
            tries += 1
            t_step = time.monotonic() + 0.1
            while time.monotonic() < t_step:
                chunk = ser.read(64)
                if chunk:
                    buf += chunk
                    if ACK in buf:
                        return {"ok": True, "tries": tries, "ms": round((time.monotonic() - t0) * 1000)}
                    del buf[:-8]
        raise WriteError(f"no answer from the reader on {port} at {baud} baud - check the serial wiring "
                         f"(RS232: TX/RX crossed, GND) and rfid.TZBOT_SERIAL_BAUD")
    finally:
        try:
            ser.close()
        except Exception:
            pass


def write_id_any_baud(port: str, baud: int, tag_id: int, factory_for=None) -> dict:
    """write_id() at the baud that worked last time on this port, then the profile
    baud, then the other usual rates. Returns write_id()'s dict plus "baud"."""
    order = []
    for b in (_answered_baud.get(port), int(baud)) + BAUDS:
        if b and b not in order:
            order.append(b)
    for i, b in enumerate(order):
        fac = (lambda b=b: factory_for(b)) if factory_for else None
        try:
            r = write_id(port, b, tag_id, timeout=1.0 if i == 0 else 0.6, serial_factory=fac)
        except WriteError as e:
            if str(e).startswith("cannot open"):
                raise
            continue
        _answered_baud[port] = b
        r["baud"] = b
        return r
    raise WriteError(f"no answer from the reader on {port} at {', '.join(map(str, order))} baud - check the "
                     f"serial wiring (RS485: A/B swapped? GND; RS232: TX/RX crossed, GND) and that the reader has power")
