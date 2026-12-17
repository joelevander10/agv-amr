"""Wonsor LR-S005 bracket for "AMR QA (meja 2 tingkat v3)" - trial, taped behind the scanner.

Fitted to the AMR's CAD (STEP 2026-12-04): the steel nanoScan3 bracket is REMOVED and this
printed L-bracket is taped (3M VHB) to the vertical plates behind it - the lower frame plate
(front face 3 mm proud, up to 51 mm above the shelf) and the blue lidar plate above it. The
back of the bracket has a matching 3 mm step, so both plates carry tape. The Wonsor stands
upright on the shelf, bolted with 3 x M5 from below.

Frame: X forward, Y left, Z up; origin = the scanner's rotation axis on the shelf's top face.
In the AMR CAD (X lateral, Y up, Z backwards) that point is (173, -46.5, -827.5):
    x_cad = 173 - y,   y_cad = -46.5 + z,   z_cad = -827.5 - x
For the URDF (vehicle.amr-qr-01.yaml): drive axle at z_cad -57.0, wheel centre 90.5 above the
floor, so laser_x = 0.770 and laser_z = 0.035 (scan plane 125 mm above the floor).

Clearances found in the CAD (place.py / clash check):
  scanner top    43.5  vs the front cover's lower edge  ~48     (4.5 mm)
  shelf bottom  -52.5  vs the bumper's top edge          -54.7   (2.2 mm)
  shelf sides    x 118..228 vs the lower front lips at x <113.6 and >232 (4 mm each side)
  scan plane    y_cad +15.5 (62 mm above the shelf), inside the front opening (-57..+48);
                clear of the AMR's own body to +-105 deg (beyond that it sees the sides)
  scanner front 4 mm behind where the steel bracket's front edge was

    python3 wonsor_amr_qa_bracket.py  ->  wonsor_amr_qa_bracket.step / .stl
"""

import cadquery as cq

from wonsor_mount import BODY_X, BODY_X_REAR, BODY_Y, HOLE_FRONT, HOLE_REAR, SCAN_PLANE_Z, SLOT, slot2d

GAP = 35.0  # lower-frame plate (wall) to the scanner's back face: connector ~22 mm, then the
# cable bends back through CABLE_CUT and the frame plate's own opening behind it into the chassis
SHELF_T = 6.0  # M5 x 10 BUTTON head (ISO 7380, head 2.75 high) in a 3.2 mm counterbore
CLEAR_D, CBORE_D, CBORE_H = 5.6, 10.2, 3.2  # button head diameter 9.5
SHELF_W = 110.0  # narrower than the back plate: the bumper's front lips sit just outside it
FRONT_EXTRA = 8.0
BACK_W = 130.0  # back plate width (tape area)
BACK_T = 8.0
BACK_UP = 136.5  # back plate top above the shelf top (the Wonsor is blind behind: 45..315 deg)
STEP_Z = 51.0  # above this (shelf-top frame) the wall steps 3 mm back: the blue plate
STEP_D = 3.0
GUSSET_T, GUSSET_L = 8.0, 25.0
CABLE_CUT = (48.0, 32.0)  # width x height in the back plate, centred: matches the frame plate's opening
ENGRAVE = 0.6

X_WALL = BODY_X_REAR - GAP  # -91
X_FRONT = BODY_X_REAR + BODY_X + FRONT_EXTRA
SY, BY = SHELF_W / 2, BACK_W / 2


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def bracket():
    shelf = box(X_WALL, X_FRONT, -SY, SY, -SHELF_T, 0.0).edges("|Z and >X").fillet(6.0)
    back = box(X_WALL, X_WALL + BACK_T, -BY, BY, -SHELF_T, BACK_UP)
    pad = box(X_WALL - STEP_D, X_WALL, -BY, BY, STEP_Z + 1.0, BACK_UP)  # onto the blue plate
    b = shelf.union(back).union(pad)
    cw, ch = CABLE_CUT
    b = b.cut(box(X_WALL - STEP_D - 1, X_WALL + BACK_T + 1, -cw / 2, cw / 2, 0.0, ch))
    # gussets on top of the shelf, behind the scanner (it stands from x = BODY_X_REAR forward)
    for yc in (-SY + GUSSET_T / 2, SY - GUSSET_T / 2):
        pts = [(X_WALL + BACK_T, 0.0), (X_WALL + BACK_T + GUSSET_L, 0.0), (X_WALL + BACK_T, GUSSET_L + 10)]
        b = b.union(cq.Workplane("XZ").polyline(pts).close().extrude(GUSSET_T / 2, both=True).translate((0, yc, 0)))
    # M5 slots and button-head counterbores from below
    base = lambda: cq.Workplane("XY").workplane(offset=-SHELF_T - 1)  # noqa: E731
    fx, fy = HOLE_FRONT
    tool = slot2d(base(), fx, fy, 2 * SLOT, CLEAR_D, True).extrude(SHELF_T + 2)
    cb = slot2d(base(), fx, fy, 2 * SLOT, CBORE_D, True).extrude(CBORE_H + 1)
    for x, y in HOLE_REAR:
        tool = tool.union(slot2d(base(), x, y, 2 * SLOT, CLEAR_D, False).extrude(SHELF_T + 2))
        cb = cb.union(slot2d(base(), x, y, 2 * SLOT, CBORE_D, False).extrude(CBORE_H + 1))
    b = b.cut(tool).cut(cb)
    # cable-tie slots in the back plate (backup strap), beside the gussets
    for zc in (BACK_UP - 15, BACK_UP - 55):
        for yc in (-BY + 9, BY - 9):
            b = b.cut(
                cq.Workplane("YZ").workplane(offset=X_WALL - STEP_D - 1).center(yc, zc)
                .slot2D(12, 5, angle=90).extrude(BACK_T + STEP_D + 2)
            )
    # engravings: outline, rotation-axis cross, side notches, front arrow
    top = cq.Workplane("XY").workplane(offset=-ENGRAVE)
    cx = BODY_X_REAR + BODY_X / 2
    marks = top.center(cx, 0).rect(BODY_X + 1.0, BODY_Y + 1.0).extrude(ENGRAVE + 1).cut(
        top.center(cx, 0).rect(BODY_X, BODY_Y).extrude(ENGRAVE + 1)
    )
    marks = marks.union(top.center(0, 0).rect(10, 0.8).extrude(ENGRAVE + 1))
    marks = marks.union(top.center(0, 0).rect(0.8, 10).extrude(ENGRAVE + 1))
    for yc in (-SY, SY):
        marks = marks.union(base().center(0, yc).rect(1.2, 3).extrude(SHELF_T + 2))
    ax = X_FRONT - 1.5
    marks = marks.union(top.polyline([(ax, 0), (ax - 5, 4), (ax - 5, -4)]).close().extrude(ENGRAVE + 1))
    return b.cut(marks)


if __name__ == "__main__":
    part = bracket()
    cq.exporters.export(part, "wonsor_amr_qa_bracket.step")
    cq.exporters.export(part, "wonsor_amr_qa_bracket.stl", tolerance=0.02, angularTolerance=0.1)
    bb = part.val().BoundingBox()
    print(f"bracket {bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} mm, volume {part.val().Volume() / 1000:.1f} cm3")
    print(f"rotation axis {-X_WALL:.0f} mm in front of the lower plate; scan plane {SCAN_PLANE_Z:.0f} mm above the shelf")
