"""Wonsor LR-S005 wall bracket for the AMR QR (trial) - CadQuery.

An L-bracket: a vertical back plate taped (3M VHB) to a vertical face of the AMR BEHIND the
scanner, and a shelf the scanner bolts onto with 3 x M5 from below. The scanner's connector
and cable leave its back, so the shelf holds the scanner GAP mm in front of the wall and has a
slot behind it for the cable to drop through. Two side gussets stiffen the shelf.

Frame: X forward, Y left, Z up. Origin = the scanner's rotation axis on the shelf's TOP face
(= the scanner's bottom face). Scanner holes as read off the manual (wonsor_mount.py): slots
+-1.5 mm; print wonsor_fit_test_2mm.stl first.

    python3 wonsor_wall_bracket.py  ->  wonsor_wall_bracket.step / .stl
"""

import cadquery as cq

from wonsor_mount import BODY_X, BODY_X_REAR, BODY_Y, CBORE_D, CBORE_H, CLEAR_D, HOLE_FRONT, HOLE_REAR
from wonsor_mount import SCAN_PLANE_Z, SLOT, slot2d

# ---- the bracket ------------------------------------------------------------------------------
GAP = 45.0  # wall to the scanner's back face: the connector (~22 mm) and the cable bend
SHELF_T = 10.0  # 5.5 counterbore + 4.5 under the screw head
FRONT_EXTRA = 8.0  # shelf ahead of the scanner
WIDTH = 130.0  # along Y; the back plate is as wide (tape area)
BACK_T = 8.0
BACK_H = 110.0  # back plate height, DOWN from the shelf's top face (tape area WIDTH x BACK_H)
LEG_DOWN = True  # False: the back plate goes UP behind the scanner (stays below the scan plane)
GUSSET_T = 8.0
GUSSET_X = 70.0  # how far forward the gussets reach under the shelf
CABLE_SLOT = (34.0, 50.0)  # X x Y slot in the shelf behind the scanner, for the cable
ENGRAVE = 0.6

X_WALL = BODY_X_REAR - GAP
X_FRONT = BODY_X_REAR + BODY_X + FRONT_EXTRA
Y1 = WIDTH / 2


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def bracket():
    shelf = box(X_WALL, X_FRONT, -Y1, Y1, -SHELF_T, 0.0).edges("|Z and >X").fillet(6.0)
    if LEG_DOWN:
        back = box(X_WALL, X_WALL + BACK_T, -Y1, Y1, -BACK_H, 0.0)
    else:
        top = min(BACK_H - SHELF_T, SCAN_PLANE_Z - 15.0)  # never into the scan plane
        back = box(X_WALL, X_WALL + BACK_T, -Y1, Y1, -SHELF_T, top)
    b = shelf.union(back)
    # gussets: right triangles under the shelf (LEG_DOWN) or above it at the sides (up)
    for yc in (-Y1 + GUSSET_T / 2, Y1 - GUSSET_T / 2):
        if LEG_DOWN:
            pts = [(X_WALL + BACK_T, -SHELF_T), (X_WALL + BACK_T + GUSSET_X, -SHELF_T), (X_WALL + BACK_T, -BACK_H + 5)]
        else:
            pts = [(X_WALL + BACK_T, 0.0), (X_WALL + BACK_T + 25.0, 0.0), (X_WALL + BACK_T, 25.0)]
        g = cq.Workplane("XZ").polyline(pts).close().extrude(GUSSET_T / 2, both=True).translate((0, yc, 0))
        b = b.union(g)
    # inner fillet where shelf meets back plate
    # M5 clearance slots and counterbores from below
    fx, fy = HOLE_FRONT
    base = lambda: cq.Workplane("XY").workplane(offset=-SHELF_T - 1)  # noqa: E731
    tool = slot2d(base(), fx, fy, 2 * SLOT, CLEAR_D, True).extrude(SHELF_T + 2)
    cb = slot2d(base(), fx, fy, 2 * SLOT, CBORE_D, True).extrude(CBORE_H + 1)
    for x, y in HOLE_REAR:
        tool = tool.union(slot2d(base(), x, y, 2 * SLOT, CLEAR_D, False).extrude(SHELF_T + 2))
        cb = cb.union(slot2d(base(), x, y, 2 * SLOT, CBORE_D, False).extrude(CBORE_H + 1))
    b = b.cut(tool).cut(cb)
    # cable slot behind the scanner
    sx, sy = CABLE_SLOT
    xc = (X_WALL + BACK_T + BODY_X_REAR) / 2
    b = b.cut(base().center(xc, 0).slot2D(sy, sx, angle=90).extrude(SHELF_T + 2))
    # cable-tie slots in the back plate, for a backup strap
    for zc in ((-BACK_H + 15, -40) if LEG_DOWN else (15,)):
        for yc in (-Y1 + 18, Y1 - 18):
            b = b.cut(
                cq.Workplane("YZ").workplane(offset=X_WALL - 1).center(yc, zc).slot2D(12, 5, angle=90).extrude(BACK_T + 2)
            )
    # engravings on the shelf: scanner outline, FRONT arrow, rotation-axis cross + side notches
    top = cq.Workplane("XY").workplane(offset=-ENGRAVE)
    cx = BODY_X_REAR + BODY_X / 2
    marks = top.center(cx, 0).rect(BODY_X + 1.0, BODY_Y + 1.0).extrude(ENGRAVE + 1).cut(
        top.center(cx, 0).rect(BODY_X, BODY_Y).extrude(ENGRAVE + 1)
    )
    marks = marks.union(top.center(0, 0).rect(10, 0.8).extrude(ENGRAVE + 1))
    marks = marks.union(top.center(0, 0).rect(0.8, 10).extrude(ENGRAVE + 1))
    for yc in (-Y1, Y1):
        marks = marks.union(base().center(0, yc).rect(1.2, 3).extrude(SHELF_T + 2))
    ax = X_FRONT - 1.5
    marks = marks.union(top.polyline([(ax, 0), (ax - 5, 4), (ax - 5, -4)]).close().extrude(ENGRAVE + 1))
    return b.cut(marks)


if __name__ == "__main__":
    part = bracket()
    cq.exporters.export(part, "wonsor_wall_bracket.step")
    cq.exporters.export(part, "wonsor_wall_bracket.stl", tolerance=0.02, angularTolerance=0.1)
    bb = part.val().BoundingBox()
    print(f"bracket {bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} mm, volume {part.val().Volume() / 1000:.1f} cm3")
    print(f"scanner back face {GAP:.0f} mm in front of the wall; rotation axis {-X_WALL:.0f} mm in front of it")
    print(f"scan plane {SCAN_PLANE_Z:.0f} mm above the shelf top")
