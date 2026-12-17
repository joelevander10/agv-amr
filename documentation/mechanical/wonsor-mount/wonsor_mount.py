"""Wonsor LR-S005 tape-mount adapter plate for the AMR QR (trial) - CadQuery.

The scanner bolts onto the plate with 3 x M5 from below (heads sunk in counterbores, so the
underside stays flat); the plate's flat underside takes 3M VHB tape on the AMR.

Frame: X forward, Y left, Z up. Origin = the scanner's rotation axis, on the plate's TOP face
(= the scanner's bottom face). Scanner dimensions read off the LR-S005 manual's drawing
(V1.01, §3) at 1:1 scale - holes good to about +-1 mm, hence the slots. MEASURE YOUR UNIT and
change HOLE_* below if they differ; print the test plate first.

    python3 wonsor_mount.py   ->  STEP + STL of the plate and of the 2 mm fit-test plate
"""

import cadquery as cq

# ---- the scanner (manual drawing; VERIFY on the unit) --------------------------------------
BODY_X, BODY_Y = 92.0, 100.0  # bottom footprint: depth (front-back) x width
BODY_X_REAR = -46.0  # rear face (the connector and cable leave here) from the rotation axis
HOLE_FRONT = (26.0, 0.0)  # M5 x 8 deep, on the centre line, ahead of the rotation axis
HOLE_REAR = [(-34.0, 35.0), (-34.0, -35.0)]  # M5 x 8 deep, 70 mm apart, 60 mm behind the front one
SCAN_PLANE_Z = 62.0  # scan plane above the scanner's bottom face (manual: 62; VERIFY)

# ---- the plate --------------------------------------------------------------------------------
T = 10.0  # thickness: 5.5 counterbore + 4.5 under the head
FRONT_EXTRA = 28.0  # plate ahead of the scanner: tape area and the FRONT arrow
SIDE_EXTRA = 15.0  # each side
CORNER_R = 8.0
CLEAR_D = 5.6  # M5 clearance
CBORE_D, CBORE_H = 9.6, 5.5  # M5 socket head (8.5 x 5) + clearance
SLOT = 1.5  # +- adjustment: front hole slotted sideways, rear holes front-back
TIE_W, TIE_L = 4.5, 10.0  # cable-tie slots at the corners (backup strap)
ENGRAVE = 0.6

X0 = BODY_X_REAR
X1 = BODY_X_REAR + BODY_X + FRONT_EXTRA
Y1 = BODY_Y / 2 + SIDE_EXTRA
LX, LY = X1 - X0, 2 * Y1
CX = (X0 + X1) / 2


def slot2d(wp, x, y, length, d, along_y):
    """A stadium slot of total travel `length` (centre to centre) at (x, y)."""
    return wp.center(x, y).slot2D(length + d, d, angle=90 if along_y else 0).center(-x, -y)


def plate(thickness=T, test=False):
    t = thickness
    p = cq.Workplane("XY").box(LX, LY, t, centered=(True, True, False)).translate((CX, 0, -t))
    p = p.edges("|Z").fillet(CORNER_R)
    # M5 clearance slots, through
    cut = cq.Workplane("XY").workplane(offset=-t - 1)
    fx, fy = HOLE_FRONT
    tool = slot2d(cut, fx, fy, 2 * SLOT, CLEAR_D, along_y=True).extrude(t + 2)
    for x, y in HOLE_REAR:
        tool = tool.union(
            slot2d(cq.Workplane("XY").workplane(offset=-t - 1), x, y, 2 * SLOT, CLEAR_D, along_y=False).extrude(
                t + 2
            )
        )
    p = p.cut(tool)
    if not test:
        # counterbores from below (the underside stays flat for the tape)
        cb = slot2d(cq.Workplane("XY").workplane(offset=-t - 1), fx, fy, 2 * SLOT, CBORE_D, True).extrude(
            CBORE_H + 1
        )
        for x, y in HOLE_REAR:
            cb = cb.union(
                slot2d(cq.Workplane("XY").workplane(offset=-t - 1), x, y, 2 * SLOT, CBORE_D, False).extrude(
                    CBORE_H + 1
                )
            )
        p = p.cut(cb)
        # cable-tie slots at the four corners
        for sx in (X0 + 9, X1 - 9):
            for sy in (-Y1 + 7, Y1 - 7):
                p = p.cut(
                    cq.Workplane("XY")
                    .workplane(offset=-t - 1)
                    .center(sx, sy)
                    .slot2D(TIE_L, TIE_W, angle=0)
                    .extrude(t + 2)
                )
    # engravings on the top face: the scanner's outline, the centre line, the FRONT arrow and
    # the rotation axis (measure laser_x from the drive-wheel axle to this cross)
    top = cq.Workplane("XY").workplane(offset=-ENGRAVE)
    outline = (
        top.center(BODY_X_REAR + BODY_X / 2, 0).rect(BODY_X + 1.0, BODY_Y + 1.0).extrude(ENGRAVE + 1)
        .cut(top.center(BODY_X_REAR + BODY_X / 2, 0).rect(BODY_X, BODY_Y).extrude(ENGRAVE + 1))
    )
    marks = outline
    marks = marks.union(top.center(BODY_X_REAR + BODY_X + 4, 0).rect(FRONT_EXTRA - 6, 0.8).extrude(ENGRAVE + 1))
    ax = BODY_X_REAR + BODY_X + FRONT_EXTRA - 4  # arrow tip
    arrow = top.polyline([(ax, 0), (ax - 9, 6), (ax - 9, -6)]).close().extrude(ENGRAVE + 1)
    marks = marks.union(arrow)
    marks = marks.union(top.center(0, 0).rect(10, 0.8).extrude(ENGRAVE + 1))
    marks = marks.union(top.center(0, 0).rect(0.8, 10).extrude(ENGRAVE + 1))
    # side notches at the rotation axis, visible with the scanner on
    for sy in (-Y1, Y1):
        marks = marks.union(cq.Workplane("XY").workplane(offset=-t - 1).center(0, sy).rect(1.2, 3).extrude(t + 2))
    if not test:
        try:
            txt = (
                cq.Workplane("XY")
                .workplane(offset=-ENGRAVE)
                .center(BODY_X_REAR + BODY_X + FRONT_EXTRA / 2, -16)
                .text("FRONT", 6, ENGRAVE + 1, kind="bold", halign="center", valign="center")
            )
            marks = marks.union(txt)
        except Exception:  # noqa: BLE001 - no font: the arrow says it
            pass
    return p.cut(marks)


if __name__ == "__main__":
    full = plate()
    test = plate(2.0, test=True)
    cq.exporters.export(full, "wonsor_tape_adapter.step")
    cq.exporters.export(full, "wonsor_tape_adapter.stl", tolerance=0.02, angularTolerance=0.1)
    cq.exporters.export(test, "wonsor_fit_test_2mm.step")
    cq.exporters.export(test, "wonsor_fit_test_2mm.stl", tolerance=0.02, angularTolerance=0.1)
    bb = full.val().BoundingBox()
    print(f"plate {bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} mm, volume {full.val().Volume() / 1000:.1f} cm3")
    print(f"scan plane {SCAN_PLANE_Z + T:.1f} mm above the AMR surface (plate {T} + scanner {SCAN_PLANE_Z})")
