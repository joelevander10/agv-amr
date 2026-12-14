# AGV Tag — Flipper Zero app for the AGV KIM2A route tags

Read and write the TZBOT route tags (NXP ICODE SLIX, ISO 15693) directly on the Flipper, no laptop.
The TZBOT reads the tag ID from **block 0**; the AGV uses its last two bytes:
block 0 = `00 00 00 AC` → AGV tag `00AC`. The app changes **only block 0**.

Built for **Unleashed firmware unlshd-097** (app API 88.30). On another firmware version the Flipper may
say "API mismatch": update the Flipper to that Unleashed release, or rebuild (below).

## Install (once)

1. Connect the Flipper to the laptop, open **qFlipper** → File manager → SD Card → `apps` → `NFC`.
2. Drag `agv_tag.fap` into that folder.
3. On the Flipper: **Apps → NFC → AGV Tag**.

## Use

| Menu | What it does |
|---|---|
| **Read tag** | Hold the tag flat on the back of the Flipper. Shows `AGV tag 00AC`, its route name, block 0 and the UID. **Copy** = write the same number to another tag, **Again** = read the next tag. |
| **Write route tag** | List of all AGV1 route tags (speed zones, forks 1–12, lines 1–12, track, branch exit, straight zone, stations, checkpoint, homepost). Pick one, hold the tag to the Flipper. |
| **Write number (hex)** | Type any number, e.g. `00 15`, then hold the tag. |

After a write the app reads the tag again and shows **Written 00AC — Read back: OK**.
**Next tag** writes the same number to another tag (for doubled tags). Then check the tag on the AGV's
RFID page (TAG UNDER READER).

Errors: "No answer" = tag moved during the write, try again; "Block 0 is locked" = that tag cannot be rewritten.

## Change the route list

The list comes from `profiles/agv1_kim.json`. After changing tag numbers in the profile:

```
python3 tools/flipper_agv_tag/make_route_tags.py
```

and rebuild.

## Build

Copy this folder to `applications_user/agv_tag` of the Unleashed firmware source (tag `unlshd-097`) and run
`./fbt fap_agv_tag`; the app is `build/f7-firmware-C/.extapps/agv_tag.fap`.
