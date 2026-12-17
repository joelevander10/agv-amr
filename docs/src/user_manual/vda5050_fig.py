#!/usr/bin/env python3
"""VDA 5050 figures for the User Manual (vector SVG, inlined by build.py).

    python3 docs/src/user_manual/vda5050_fig.py      -> fig/vda5050_flow.svg, fig/vda5050_traffic.svg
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


def tag(s, x, y, t, color, below):
    s.rect(x - 13, y - 9, 26, 18, fill=color, stroke=INK, sw=1.2, rx=3)
    s.text(x, y + (34 if below else -18), t, 14, "middle", "bold")


def traffic():
    s = Svg(1000, 610)
    # zone under the tape: from the clearance points to the exit tag
    s.add(f'<path d="M430 120 L810 120" fill="none" stroke="#f2c4c4" stroke-width="30"/>')
    s.add(f'<path d="M452 236 C 470 170 520 120 600 120" fill="none" stroke="#f2c4c4" stroke-width="30"/>')
    s.text(705, 178, "SHARED ZONE: one AGV at a time", 13.5, "middle", "bold", DARK_RED)
    # tape
    s.line([(40, 120), (960, 120)], stroke=INK, sw=7)
    s.add(f'<path d="M40 300 L340 300 C 450 300 480 120 600 120" fill="none" stroke="{INK}" stroke-width="7"/>')
    arrow(s, 50, 60, 150, INK)
    s.text(160, 65, "travel direction", 13, fill=GREY, italic=True)
    s.text(40, 152, "MAIN LINE", 13, weight="bold", fill=GREY)
    s.text(40, 335, "CABANG 1", 13, weight="bold", fill=GREY)
    # clearance points
    for x1, y1, x2, y2 in ((430, 100, 430, 140), (440, 228, 466, 244)):
        s.line([(x1, y1), (x2, y2)], stroke=RED, sw=3)
    s.text(430, 92, "clearance", 11.5, "middle", fill=RED)
    s.text(478, 262, "clearance", 11.5, fill=RED)
    # tags: main line (labels above), branch (labels below)
    tag(s, 230, 120, "", PALE, False); s.text(230, 102, "0014", 14, "middle", "bold")
    s.text(230, 160, "SLOW", 12, "middle", fill=GREY)
    tag(s, 330, 120, "", "#f6c445", False); tag(s, 360, 120, "", "#f6c445", False)
    s.text(345, 102, "01E1 ×2", 14, "middle", "bold"); s.text(345, 160, "wait (main)", 12, "middle", fill=GREY)
    tag(s, 820, 120, "", "#f6c445", False)
    s.text(820, 102, "00F1", 14, "middle", "bold"); s.text(820, 160, "exit: zone free", 12, "middle", fill=GREY)
    tag(s, 150, 300, "", PALE, True); s.text(150, 282, "0014", 14, "middle", "bold")
    s.text(150, 335, "SLOW", 12, "middle", fill=GREY)
    tag(s, 250, 300, "", "#f6c445", True); tag(s, 280, 300, "", "#f6c445", True)
    s.text(265, 282, "00E1 ×2", 14, "middle", "bold"); s.text(265, 335, "wait (branch)", 12, "middle", fill=GREY)
    s.rect(640, 230, 330, 92, fill="#fff", stroke=GREY, sw=1)
    s.add('<rect x="656" y="246" width="18" height="14" fill="#f6c445" stroke="#222" stroke-width="1"/>')
    s.text(684, 258, "new traffic tag (unique ID)", 12.5)
    s.add(f'<rect x="656" y="270" width="18" height="14" fill="{PALE}" stroke="#222" stroke-width="1"/>')
    s.text(684, 282, "SLOW tag 0014 (stop within ~0.1 m)", 12.5)
    s.line([(665, 296), (665, 312)], stroke=RED, sw=3)
    s.text(684, 308, "the stop must end before this", 12.5)
    # the three steps
    steps = [("1", "Both AGVs ask", "Each order is released only", "up to its wait tag (base);", "the zone is the horizon."),
             ("2", "One gets the zone", "Fleet: order update releases", "the zone. The other AGV stops", "at its wait tag and waits."),
             ("3", "Exit tag 00F1", "Zone free: the waiting AGV", "gets its update and drives", "on by itself (no START).")]
    for i, (n, a, b, c, d) in enumerate(steps):
        x = 20 + i * 330
        s.rect(x, 380, 300, 150, fill=LIGHT if n == "2" else "#fff", stroke=DARK_RED if n == "2" else INK, sw=1.8)
        s.add(f'<circle cx="{x + 28}" cy="410" r="16" fill="{RED}"/>')
        s.text(x + 28, 416, n, 16, "middle", "bold", "#fff")
        s.text(x + 54, 416, a, 14.5, weight="bold")
        for k, line in enumerate((b, c, d)):
            s.text(x + 16, 452 + k * 22, line, 13)
        if i < 2:
            arrow(s, x + 303, 455, x + 327, INK)
    s.text(500, 568, "Missed wait tag: the AGV reads a node that is not released (00F1) and stops at once.", 13,
           "middle", "bold", DARK_RED)
    s.text(500, 592, "Broker lost while waiting: the AGV keeps waiting.", 13, "middle", "bold", DARK_RED)
    return s


if __name__ == "__main__":
    flow().save(os.path.join(HERE, "fig", "vda5050_flow.svg"), "VDA 5050 fleet manager flow")
    traffic().save(os.path.join(HERE, "fig", "vda5050_traffic.svg"), "VDA 5050 traffic control at a merge")
    print("written fig/vda5050_flow.svg, fig/vda5050_traffic.svg")
