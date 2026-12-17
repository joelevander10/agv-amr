#!/usr/bin/env python3
"""VDA 5050 figure for the User Manual (vector SVG, inlined by build.py).

    python3 docs/src/user_manual/vda5050_fig.py      -> fig/vda5050_flow.svg
"""
import os

from wiring import BLUE, DARK_RED, GREY, INK, LIGHT, PALE, RED, Svg

HERE = os.path.dirname(os.path.abspath(__file__))


def arrow(s, x1, y, x2, color):
    s.line([(x1, y), (x2, y)], stroke=color, sw=2.2)
    d = 10 if x2 > x1 else -10
    s.add(f'<polygon points="{x2},{y} {x2 - d},{y - 6} {x2 - d},{y + 6}" fill="{color}"/>')


def flow():
    s = Svg(1000, 640)
    # ── who talks to whom
    boxes = [(20, "FLEET MANAGER", "PC / server", "test page: tools/vda5050_fleet_test.py"),
             (365, "MQTT BROKER", "Mosquitto on the AGV PC", "port 1883, LAN"),
             (710, "AGV KIM2A", "core/vda5050.py", "uagv/v2/IGP/KIM2A-1/…")]
    for x, t, a, b in boxes:
        s.rect(x, 20, 270, 92, fill=LIGHT if t == "AGV KIM2A" else PALE, stroke=DARK_RED if t == "AGV KIM2A" else INK, sw=2)
        s.text(x + 135, 50, t, 17, "middle", "bold")
        s.text(x + 135, 74, a, 13, "middle")
        s.text(x + 135, 96, b, 11.5, "middle", fill=GREY)
    for x1, x2 in ((290, 365), (635, 710)):
        arrow(s, x1 + 4, 50, x2 - 4, BLUE)
        arrow(s, x2 - 4, 86, x1 + 4, RED)
    s.text(500, 140, "order, instantActions (pause / resume / cancel)  ▶", 13, "middle", "bold", BLUE)
    s.text(500, 160, "◀  state (every change + every 10 s), connection, factsheet", 13, "middle", "bold", RED)

    # ── route as nodes and edges
    s.rect(20, 190, 960, 170, fill="#fff", stroke=GREY, sw=1.2, dash="6 4")
    s.text(36, 214, "AN ORDER = THE ROUTE AS RFID TAGS (nodes) AND TAPE (edges)", 12.5, weight="bold", fill=DARK_RED)
    xs = [110, 330, 550, 770, 920]
    s.line([(xs[0], 290), (xs[-1], 290)], stroke=INK, sw=7)
    labels = [("0000", "homepost"), ("00AA", "fork SCB"), ("00C1", "line SCB"), ("STATION", "trolley stop"), ("0000", "homepost")]
    for x, (t, n) in zip(xs, labels):
        if t == "STATION":
            s.rect(x - 34, 276, 68, 28, fill=PALE, stroke=INK, sw=1.4, rx=4)
            s.text(x, 295, "STOP", 12, "middle", "bold")
        else:
            s.add(f'<circle cx="{x}" cy="290" r="13" fill="#fff" stroke="{DARK_RED}" stroke-width="2.4"/>')
        s.text(x, 262, t, 15, "middle", "bold")
        s.text(x, 330, n, 12, "middle", fill=GREY)
    s.text(220, 280, "edge = tape", 11.5, "middle", fill=GREY, italic=True)
    s.text(36, 350, "Each tag the AGV reads is reported back (lastNodeId); the tags still to go (nodeStates) get shorter.",
           12.5, fill=INK)

    # ── the four steps
    steps = [("1", "Order arrives", "AGV selects the line (like", "Pilih Cabang), stays ARMED.", "HOME: PRESS START"),
             ("2", "Operator presses", "START on the AGV", "(nothing from the fleet", "can start it)"),
             ("3", "AGV drives the route", "reports every tag; PAUSE /", "RESUME / CANCEL from the", "fleet act at once"),
             ("4", "Homepost 0000", "order finished, ARMED.", "Ready for the next order.", "")]
    for i, (n, a, b, c, d) in enumerate(steps):
        x = 20 + i * 245
        s.rect(x, 390, 225, 150, fill=LIGHT if n == "2" else "#fff", stroke=DARK_RED if n == "2" else INK, sw=1.8)
        s.add(f'<circle cx="{x + 28}" cy="420" r="16" fill="{RED}"/>')
        s.text(x + 28, 426, n, 16, "middle", "bold", "#fff")
        s.text(x + 54, 426, a, 14.5, weight="bold")
        for k, line in enumerate((b, c, d)):
            s.text(x + 16, 462 + k * 22, line, 13)
        if i < 3:
            arrow(s, x + 228, 465, x + 242, INK)
    s.text(500, 580, "Refused: orders in MANUAL, EMERGENCY or SYSTEM ERROR, and a 2nd order while one runs.", 13, "middle",
           "bold", DARK_RED)
    s.text(500, 604, "The fleet manager can never clear an emergency: that is always RESET on the AGV.", 13, "middle",
           "bold", DARK_RED)
    return s


if __name__ == "__main__":
    flow().save(os.path.join(HERE, "fig", "vda5050_flow.svg"), "VDA 5050 fleet manager flow")
    print("written fig/vda5050_flow.svg")
