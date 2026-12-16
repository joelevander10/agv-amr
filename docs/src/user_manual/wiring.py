#!/usr/bin/env python3
"""
Wiring diagrams for the AGV KIM2A User Manual (vector SVG, inlined by build.py).

    python3 docs/src/user_manual/wiring.py      -> fig/wiring_io.svg, fig/wiring_comm.svg

Signals, channels, addresses and CAN nodes are taken from profiles/agv1_kim.json and
the README. Power distribution, fuses, terminal numbers and wire colours (except the
TZBOT cable) are not recorded in the controller and are deliberately not drawn.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
INK, RED, DARK_RED, GREY, LIGHT, PALE = "#1d2433", "#d62828", "#8e1b1b", "#6b7280", "#fcf4f4", "#f3f4f6"
BLUE = "#1d3c78"
FONT = "Fira Sans, DejaVu Sans, sans-serif"


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.items = w, h, []

    def add(self, s):
        self.items.append(s)

    def rect(self, x, y, w, h, fill="#fff", stroke=INK, sw=1.6, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(self, pts, stroke=INK, sw=1.6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.add(f'<polyline points="{p}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"{d}/>')

    def text(self, x, y, s, size=14, anchor="start", weight="normal", fill=INK, italic=False):
        st = ' font-style="italic"' if italic else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{st}>{s}</text>')

    def dot(self, x, y, r=4, fill=INK):
        self.add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}"/>')

    def term(self, x, y):
        self.add(f'<circle cx="{x}" cy="{y}" r="4.2" fill="#fff" stroke="{INK}" stroke-width="1.4"/>')

    def resistor(self, x, y1, y2, label):
        m = (y1 + y2) / 2
        self.line([(x, y1), (x, m - 14)])
        self.line([(x, m + 14), (x, y2)])
        self.rect(x - 7, m - 14, 14, 28, fill="#fff", rx=2, sw=1.4)
        self.text(x + 12, m + 5, label, 12, fill=DARK_RED)

    def save(self, path, title):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
                f'font-family="{FONT}" role="img" aria-label="{title}" style="width:100%;height:auto">')
        open(path, "w", encoding="utf-8").write(head + "\n" + "\n".join(self.items) + "\n</svg>\n")


def io_diagram():
    s = Svg(1000, 1150)
    row = lambda i: 108 + i * 44
    # DIO module
    s.rect(400, 22, 200, row(15) + 34 - 22, fill=PALE, sw=2)
    s.text(500, 46, "DIO module", 16, "middle", "bold")
    s.text(500, 66, "Modbus TCP 192.168.1.31", 12.5, "middle", fill=GREY)
    s.text(500, 82, "16 DI / 16 DO", 12.5, "middle", fill=GREY)
    for i in range(16):
        y = row(i)
        s.term(400, y); s.text(412, y + 5, f"DI{i}", 13.5, weight="bold")
        s.term(600, y); s.text(588, y + 5, f"DO{i}", 13.5, "end", weight="bold")

    # ── left: operator panel DI0-3
    s.rect(40, row(0) - 46, 290, row(3) - row(0) + 76, fill=LIGHT, stroke=DARK_RED)
    s.text(52, row(0) - 26, "OPERATOR PANEL", 12, weight="bold", fill=DARK_RED)
    for i, (a, b) in enumerate([("START", "pushbutton, rising edge"), ("RESET", "pushbutton, rising edge"),
                                ("MAN / AUTO selector", "ON = MANUAL"), ("EMERGENCY stop", "ON = emergency (latched)")]):
        y = row(i)
        s.text(52, y + 1, a, 14, weight="bold"); s.text(52, y + 16, b, 11.5, fill=GREY)
        s.term(330, y); s.line([(330, y), (400, y)])
    # pendant DI4-7
    for i in range(4, 8):
        s.line([(360, row(i)), (400, row(i))], stroke=GREY, sw=1.2, dash="4 3")
    s.text(350, (row(4) + row(7)) / 2 + 5, "not used (jog pendant)", 12.5, "end", fill=GREY, italic=True)
    # prox DI8
    s.rect(130, row(8) - 20, 200, 40, fill="#fff")
    s.text(142, row(8) - 2, "Station proximity", 13.5, weight="bold"); s.text(142, row(8) + 13, "magnetic · rising edge = stop", 11, fill=GREY)
    s.term(330, row(8)); s.line([(330, row(8)), (400, row(8))])
    for i in (9, 10, 11):
        s.line([(370, row(i)), (400, row(i))], stroke=GREY, sw=1.2, dash="4 3")
    s.text(360, row(10) + 5, "spare", 12.5, "end", fill=GREY, italic=True)
    # lidar outputs DI12-15
    s.rect(40, row(12) - 52, 290, row(15) - row(12) + 82, fill="#eef2f9", stroke=BLUE)
    s.text(52, row(12) - 32, "SAFETY LIDAR  Wonsor LR-1008", 12, weight="bold", fill=BLUE)
    s.text(52, row(12) - 17, "outputs, normally closed: ON = clear", 11, fill=GREY)
    for i, (a, b) in enumerate([("Out1  READY", "ON = lidar OK"), ("Out4  OUTER field", "OFF = object → slow"),
                                ("Out3  MIDDLE field", "OFF = object → slower"), ("Out2  INNER field", "OFF = object → stop")]):
        y = row(12 + i)
        s.text(52, y + 1, a, 14, weight="bold"); s.text(190, y + 1, b, 11.5, fill=GREY)
        s.term(330, y); s.line([(330, y), (400, y)])

    # ── right: motor drivers
    def driver(i0, name, ao):
        top, bot = row(i0) - 20, row(i0 + 2) + 20
        s.rect(690, top, 230, bot - top, fill=LIGHT, stroke=DARK_RED)
        for k, lab in enumerate(["FWD", "REV", "BRAKE"]):
            y = row(i0 + k)
            s.term(690, y); s.line([(600, y), (690, y)]); s.text(702, y + 5, lab, 13.5, weight="bold")
        s.text(908, row(i0) + 5, name, 12, "end", "bold", fill=DARK_RED)
        ys = row(i0 + 1)
        s.term(920, ys); s.text(908, ys + 5, f"SPEED ← AO{ao}", 12.5, "end", weight="bold")
        s.text(908, row(i0 + 2) + 5, "BLDC · 0–5 V speed", 10.5, "end", fill=GREY)
        return ys
    yl = driver(0, "LEFT MOTOR DRIVER", 0)
    yr = driver(3, "RIGHT MOTOR DRIVER", 1)
    for i in (6, 7):
        s.line([(600, row(i)), (640, row(i))], stroke=GREY, sw=1.2, dash="4 3")
    s.text(650, (row(6) + row(7)) / 2 + 5, "spare", 12.5, fill=GREY, italic=True)
    # lidar inputs DO8-9
    s.rect(690, row(8) - 26, 240, row(9) - row(8) + 52, fill="#eef2f9", stroke=BLUE)
    s.text(702, row(8) - 10, "LIDAR FIELD-SET INPUTS", 10.5, weight="bold", fill=BLUE)
    for k, (a, b) in enumerate([("In1", "field set (ON in a branch)"), ("In2", "field set")]):
        y = row(8 + k)
        s.term(690, y); s.line([(600, y), (690, y)]); s.text(702, y + 5, a, 13.5, weight="bold"); s.text(735, y + 5, b, 11.5, fill=GREY)
    s.text(805, row(9) + 22, "same lidar LR-1008", 10.5, "middle", fill=BLUE)
    for i in (10, 11, 12, 13):
        s.line([(600, row(i)), (640, row(i))], stroke=GREY, sw=1.2, dash="4 3")
    s.text(650, (row(11) + row(12)) / 2 + 5, "spare", 12.5, fill=GREY, italic=True)
    for i, (a, b) in ((14, ("LIGHT", "ON while RUNNING")), (15, ("HORN", "ON while RUNNING"))):
        s.rect(690, row(i) - 18, 230, 36, fill="#fff")
        s.term(690, row(i)); s.line([(600, row(i)), (690, row(i))])
        s.text(702, row(i) + 5, a, 13.5, weight="bold"); s.text(760, row(i) + 5, b, 11.5, fill=GREY)

    # ── AO module and speed lines
    ay = row(15) + 70
    s.rect(400, ay, 200, 110, fill=PALE, sw=2)
    s.text(500, ay + 24, "AO module", 16, "middle", "bold")
    s.text(500, ay + 43, "Modbus TCP 192.168.1.30", 12.5, "middle", fill=GREY)
    a0, a1 = ay + 70, ay + 94
    s.term(600, a0); s.text(588, a0 + 5, "AO0", 13.5, "end", weight="bold")
    s.term(600, a1); s.text(588, a1 + 5, "AO1", 13.5, "end", weight="bold")
    s.line([(600, a0), (955, a0), (955, yl), (920, yl)], stroke=DARK_RED, sw=2)
    s.line([(600, a1), (978, a1), (978, yr), (920, yr)], stroke=DARK_RED, sw=2)
    s.text(945, a0 - 8, "left speed 0–5 V", 11.5, "end", fill=DARK_RED)
    s.text(965, a1 + 18, "right speed 0–5 V", 11.5, "end", fill=DARK_RED)
    # note box
    ny = ay + 140
    s.rect(40, ny, 920, 150, fill="#fff", stroke="#d1d5db", sw=1.2)
    s.text(56, ny + 26, "Notes", 14, weight="bold", fill=DARK_RED)
    notes = ["Channels as configured in profiles/agv1_kim.json (io_mapping, motor_channels, lidar). The IO page shows every",
             "channel live and can force a DO for wiring checks. Driver terminal names (FWD / REV / BRAKE / SPEED) are generic.",
             "Lidar fields are wired normally closed: a broken field wire reads as an object and stops the AGV.",
             "Not shown: +24 V / 0 V and the DI / DO commons, driver power and motor / Hall cables, AO 0 V to each driver's speed",
             "input common, fuses and main switch. Take these from the module, driver and lidar manuals and the panel."]
    for k, t in enumerate(notes):
        s.text(56, ny + 50 + k * 19, t, 12.5)
    s.h = ny + 165
    return s


def comm_diagram():
    s = Svg(1000, 860)
    # PC
    s.rect(370, 230, 260, 150, fill=PALE, sw=2)
    s.text(500, 258, "AGV PC (Ubuntu)", 16, "middle", "bold")
    s.text(500, 278, "controller + web HMI, port 5000", 12.5, "middle", fill=GREY)
    s.text(500, 296, "Ethernet 192.168.2.100", 12.5, "middle", fill=GREY)
    s.text(500, 312, "+ one address in each subnet", 12.5, "middle", fill=GREY)
    s.text(380, 350, "USB", 13, weight="bold", fill=DARK_RED)
    s.text(620, 350, "Ethernet", 13, "end", weight="bold", fill=DARK_RED)
    # tablet
    s.rect(400, 40, 200, 70, fill="#fff")
    s.text(500, 68, "Tablet / phone", 14, "middle", "bold")
    s.text(500, 88, "browser → http://<PC>:5000", 12, "middle", fill=GREY)
    s.line([(500, 110), (500, 230)], stroke=BLUE, sw=1.8, dash="7 5")
    s.text(510, 175, "Wi-Fi (fixed address)", 12.5, fill=BLUE)

    # Ethernet side
    s.rect(680, 285, 100, 50, fill="#fff", sw=1.6)
    s.text(730, 307, "Ethernet", 12.5, "middle", "bold"); s.text(730, 323, "switch", 12.5, "middle", "bold")
    s.line([(630, 310), (680, 310)], sw=2.2)
    devs = [(130, ["DIO module"], "192.168.1.31:502 · Modbus TCP"),
            (215, ["AO module"], "192.168.1.30:502 · Modbus TCP"),
            (305, ["Trolley PLC", "Mitsubishi FX5U"], "192.168.4.10:1280 · SLMP"),
            (405, ["AGV2 only:", "Chafon UHF RFID"], "192.168.3.200:2022 · TCP")]
    for k, (y, title, b) in enumerate(devs):
        dash = "6 4" if k == 3 else None
        col = GREY if k == 3 else INK
        h = 60 if len(title) == 1 else 76
        s.rect(820, y - h / 2, 170, h, fill="#fff", dash=dash, stroke=col)
        ty = y - h / 2 + 22
        for t in title:
            s.text(832, ty, t, 13, weight="bold", fill=col); ty += 16
        s.text(832, ty + 2, b, 10.5, fill=GREY)
        s.line([(780, 310), (800, 310), (800, y), (820, y)], sw=2.2 if k < 3 else 1.4, dash=dash, stroke=col)
    s.dot(800, 310, 3.5)

    # USB side
    usb = [(95, "USB keypad dongle", "XING WEI (evdev)"),
           (180, "USB-RS485 adapter", "TZBOT read + write · 38400")]
    for y, a, b in usb:
        s.rect(40, y - 28, 230, 56, fill="#fff")
        s.text(52, y - 5, a, 13.5, weight="bold"); s.text(52, y + 13, b, 11, fill=GREY)
    s.rect(40, 265, 230, 64, fill=LIGHT, stroke=DARK_RED)
    s.text(52, 288, "CANable2 USB-CAN", 13.5, weight="bold"); s.text(52, 305, "slcan · 500 kbit/s", 11, fill=GREY)
    s.text(52, 320, "VID 16D0 / PID 117E", 11, fill=GREY)
    s.line([(270, 95), (320, 95), (320, 300), (370, 300)], sw=1.8)
    s.line([(270, 180), (320, 180)], sw=1.8)
    s.line([(270, 297), (320, 297)], sw=1.8)
    s.dot(320, 180, 3.5); s.dot(320, 297, 3.5)

    # CAN bus
    yh, yl = 470, 492
    x0, x1 = 150, 800
    s.line([(x0, yh), (x1, yh)], stroke=DARK_RED, sw=2.6)
    s.line([(x0, yl), (x1, yl)], stroke=BLUE, sw=2.6)
    s.text(x1 + 8, yh + 5, "CAN_H", 12.5, weight="bold", fill=DARK_RED)
    s.text(x1 + 8, yl + 5, "CAN_L", 12.5, weight="bold", fill=BLUE)
    s.text((x0 + x1) / 2, yh - 12, "CAN bus · 500 kbit/s · twisted pair", 13, "middle", "bold")
    # CANable drop
    s.line([(150, 329), (150, yh)], stroke=DARK_RED, sw=2); s.line([(170, 329), (170, yl)], stroke=BLUE, sw=2)
    s.dot(150, yh, 3.5, DARK_RED); s.dot(170, yl, 3.5, BLUE)
    # terminators
    for x, lab in ((205, "120 Ω"), (770, "120 Ω")):
        s.line([(x, yh), (x, yh + 1)]); s.dot(x, yh, 3, DARK_RED); s.dot(x, yl, 3, BLUE)
        s.add(f'<rect x="{x - 6}" y="{yh + 3}" width="12" height="{yl - yh - 6}" fill="#fff" stroke="{INK}" stroke-width="1.3"/>')
        s.text(x, yl + 18, lab, 11.5, "middle", fill=INK)
    s.text(205, yl + 32, "(CANable jumper)", 10.5, "middle", fill=GREY)
    s.text(770, yl + 32, "(far end of the bus)", 10.5, "middle", fill=GREY)

    # MGS1600
    def node(x, w, title, lines, ch, cl, extra=None, fill="#fff", stroke=INK, can=True):
        s.rect(x, 560, w, 120 if not extra else 150, fill=fill, stroke=stroke)
        s.text(x + 12, 583, title, 13.5, weight="bold")
        for k, t in enumerate(lines):
            s.text(x + 12, 601 + k * 16, t, 11.5, fill=GREY)
        if can:
            s.line([(ch, yh), (ch, 560)], stroke=DARK_RED, sw=2); s.dot(ch, yh, 3.5, DARK_RED)
            s.line([(cl, yl), (cl, 560)], stroke=BLUE, sw=2); s.dot(cl, yl, 3.5, BLUE)
    node(300, 220, "MGS1600 guide sensor", ["Roboteq · CAN node 6", "0x186 · ~10 frames/s", "front, 20–40 mm over the tape"], 340, 360)
    node(560, 250, "TZBOT TZS-RFID-T0030-B", ["RS485 Mode · Broadcast 10 ms · 38400", "frame AA 53 29 01 … AE (16 bytes)", "not on the CAN bus"],
         600, 620, extra=True, fill="#eef2f9", stroke=BLUE, can=False)
    # TZBOT cable colours
    s.text(572, 668, "yellow A · green B · blue GND · red +24 V", 11, weight="bold", fill=INK)
    s.text(572, 684, "pink / brown (CAN): not connected, insulate", 11, weight="bold", fill=INK)
    s.text(572, 700, "white / grey (RS232): not used", 10.5, fill=GREY)
    # RS485 link back to the USB-RS485 adapter
    s.line([(810, 680), (850, 680), (850, 740), (20, 740), (20, 180), (40, 180)], stroke=BLUE, sw=2)
    s.text(430, 734, "RS485 (yellow A · green B · GND) to the USB-RS485 adapter — reads tags and writes tag IDs", 11.5, "middle", fill=BLUE)
    # calibration encoder
    s.rect(40, 560, 220, 90, fill="#fff", dash="6 4", stroke=GREY)
    s.text(52, 582, "Calibration encoder", 13, weight="bold", fill=GREY)
    s.text(52, 599, "CANopen node 1 · 125 kbit/s", 11, fill=GREY)
    s.text(52, 614, "only for wheel calibration:", 11, fill=GREY)
    s.text(52, 629, "on the CANable instead of the bus", 11, fill=GREY)
    s.line([(110, 560), (110, 340), (130, 340), (130, 329)], stroke=GREY, sw=1.4, dash="6 4")
    # notes
    ny = 770
    s.rect(40, ny, 920, 76, fill="#fff", stroke="#d1d5db", sw=1.2)
    s.text(56, ny + 24, "Check the bus with the power off: 60 Ω between CAN_H and CAN_L (two 120 Ω ends). 120 Ω terminators only at the", 12.5)
    s.text(56, ny + 43, "two physical ends of the bus. MGS1600 power and pin-out per the Roboteq manual (not shown). Test the links with", 12.5)
    s.text(56, ny + 62, "debugging/check_connections.py and the CAN / RFID pages of the HMI.", 12.5)
    s.h = ny + 90
    return s


def main():
    fig = os.path.join(HERE, "fig")
    io_diagram().save(os.path.join(fig, "wiring_io.svg"), "AGV KIM2A I/O wiring")
    comm_diagram().save(os.path.join(fig, "wiring_comm.svg"), "AGV KIM2A communication wiring")
    print("written fig/wiring_io.svg, fig/wiring_comm.svg")


if __name__ == "__main__":
    main()
