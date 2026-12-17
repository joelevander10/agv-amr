# Wonsor LR-S005 mounts (trial)

## For AMR QA (meja 2 tingkat v3): `wonsor_amr_qa_bracket.step` / `.stl`

Fitted to the AMR's STEP model. **Take off the steel nanoScan3 bracket first.** Then tape this
printed L-bracket (3M VHB) to the plates behind it:
- the lower frame plate: the bracket's lower back face;
- the blue lidar plate: the raised pad on the upper back face. The pad makes up the 3 mm step
  between the two plates, so both carry tape.

The Wonsor stands upright on the shelf, bolted with **3 × M5 × 10 button head (ISO 7380)** from
below. Their heads sit in 3.2 mm counterbores, so the underside stays flat.

Checked against the CAD (no part touches):

| | |
|---|---|
| Scanner top vs the front cover's lower edge | 4.5 mm clear |
| Shelf bottom vs the bumper's top edge | 2.2 mm clear |
| Shelf sides vs the bumper's front lips | about 4 mm each side (the shelf is 110 mm wide, the back plate 130 mm) |
| Scan plane | 125 mm above the floor, through the front opening. Clear of the AMR's own body to ±105° |
| Scanner front | about where the old bracket's front edge was |
| Cable | The connector points back into a 48 × 32 mm cut-out in the bracket, which lines up with the opening in the frame plate behind it |

**Software, on the amr-wonsor branch**, in `amr_description/config/vehicle.amr-qr-01.yaml`:
`laser_x: 0.770` and `laser_z: 0.035`. That is the rotation axis 0.770 m ahead of the drive
axle and the scan plane 125 mm above the floor. Measure on the AMR afterwards, from the
engraved **+**.

**Print it lying on its side** (a side face on the bed), so the L-shape lies in every layer. Use
PETG or ASA, 5 walls, 40 %+ infill, no supports.

## Generic wall bracket: taped to a vertical face BEHIND the scanner

`wonsor_wall_bracket.step` / `.stl`: an L-bracket, 145 × 130 × 110 mm. The back plate (130 ×
110 mm) goes on the AMR's vertical face with **3M VHB tape**. The scanner bolts onto the shelf
with **3 × M5 × 12** from below.

- **Distance from the wall:** the scanner's back is **45 mm from the wall**, so the connector
  (about 22 mm) and the cable bend fit. The cable drops through the slot in the shelf behind
  the scanner. The rotation axis is **91 mm in front of the wall**.
- **Back plate:** it hangs **down** from the shelf, and two side gussets carry the weight.
  The scan plane is **62 mm above the shelf top**: to put it at the nanoScan3's height, tape
  the bracket so the shelf top sits 62 mm below that height. In `wonsor_wall_bracket.py`,
  `LEG_DOWN = False` puts the back plate above the shelf instead (kept below the scan plane),
  and `GAP` changes the distance from the wall.
- **Cable-tie slots** in the back plate are for a backup strap.
- **Print it lying on its side** (one gusset flat on the bed), so the L-shape lies in every
  layer: the corner is then strongest against the scanner's weight. Use PETG or ASA, 5 walls,
  40 %+ infill. The holes then run sideways and print without supports.

## Flat plate: taped UNDER the scanner

A 120 × 130 × 10 mm plate. The scanner bolts on top with **3 × M5 × 12** socket-head screws
from below. The heads sit in counterbores, so the underside stays flat for **3M VHB tape** on
the AMR.

| File | What |
|---|---|
| `wonsor_tape_adapter.step` / `.stl` | The plate |
| `wonsor_fit_test_2mm.step` / `.stl` | 2 mm plate with only the holes and markings: print it first to check the holes line up |
| `wonsor_mount.py` | CadQuery source. Change `HOLE_FRONT`, `HOLE_REAR`, `T` and run it again |
| `wonsor_wall_bracket.py` | CadQuery source of the generic wall bracket (uses `wonsor_mount.py`) |
| `wonsor_amr_qa_bracket.py` | CadQuery source of the AMR QA bracket (uses `wonsor_mount.py`) |

- **Holes** come from the manual's drawing (§3): one M5 on the centre line 26 mm ahead of the
  rotation axis, two at 34 mm behind it and 70 mm apart. The drawing does not give exact
  positions, so the holes are **slots, ±1.5 mm**: the front one slots sideways, the rear ones
  front-to-back. That also lets you turn the scanner a little to line it up.
- **Screws:** M5 × 12. They go 7.5 mm into the scanner, and its holes are 8 mm deep. Do not use
  longer screws.
- **Engraved on top:** the scanner outline, the **FRONT** arrow (cable to the back), and a
  **+** with side notches at the **rotation axis**. Measure the lidar position `laser_x` from
  the drive-wheel axle to that mark.
- **Scan plane:** about 62 mm above the scanner's bottom, so 72 mm above the AMR surface with
  this plate. To match the nanoScan3's scan height, put a spacer under the plate or change `T`.
- **Rear edge:** flush with the scanner's back, so the connector and cable stay free.
- **Corner slots:** for a backup cable tie or strap.
- **Print:** PETG or ASA, flat side down, 5 walls, 40 %+ infill, 0.2 mm layers, no supports.
