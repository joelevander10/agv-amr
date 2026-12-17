# AGV Tag — Flipper Zero app for the AGV KIM2A route tags

Read and write the TZBOT route tags (NXP ICODE SLIX, ISO 15693) directly on the Flipper, no laptop.
The TZBOT reads the tag ID from **block 0**; the AGV uses its last two bytes:
block 0 = `00 00 00 AC` → AGV tag `00AC`. The TZBOT accepts the tag only when **block 2** holds the
check value of block 0: CRC-16/MODBUS over the 4 bytes of block 0, high byte first, then `00 00`
(`00AC` → block 2 `59 00 00 00`, `00AB` → `9B 41 00 00`). A tag with a wrong block 2 is not read at all
(DET off). The app writes **block 0 and block 2** (version 1.1; version 1.0 wrote only block 0, so only
numbers whose old block 2 happened to match could be read). `python3 tools/tzbot_tag_blocks.py` lists both
blocks for every route tag.

Built for **Unleashed firmware unlshd-097** (app API 88.30). On another firmware version the Flipper may
say "API mismatch": update the Flipper to that Unleashed release, or rebuild (below).

## Install (once)

1. Connect the Flipper to the laptop, open **qFlipper** → File manager → SD Card → `apps` → `NFC`.
2. Drag `agv_tag.fap` into that folder.
3. On the Flipper: **Apps → NFC → AGV Tag**.

## Use

| Menu | What it does |
|---|---|
| **Read tag** | Hold the tag flat on the back of the Flipper. Shows `AGV tag 00AC`, its route name, block 0 and block 2 with **OK** (the TZBOT will read it) or **BAD!** (wrong check value, the TZBOT will not). **Copy** = write the same number to another tag; on a BAD tag the button is **Fix** = rewrite this tag correctly. **Again** = read the next tag. |
| **Write route tag** | List of all AGV1 route tags (speed zones, forks 1–12, lines 1–12, track, branch exit, straight zone, stations, checkpoint, homepost) and, since version 1.2, the fleet-manager traffic tags: Wait branch 1–12 (`00E1`…`00EC`), Wait main 1–12 (`01E1`…`01EC`), Exit merge 1–12 (`00F1`…`00FC`). Pick one, hold the tag to the Flipper. |
| **Write number (hex)** | Type any number, e.g. `00 15`, then hold the tag. |

After a write the app reads the tag again and shows **Written 00AC — Read back: OK** with both blocks
(`B0 000000AC  B2 59000000`).
**Next tag** writes the same number to another tag (for doubled tags). Then check the tag on the AGV's
RFID page (TAG UNDER READER).

Errors: "No answer" = tag moved during the write, try again; "Block is locked" = that tag cannot be rewritten.

**Update from 1.0:** copy the new `agv_tag.fap` over the old one in `apps/NFC`. Tags written with 1.0 that
the AGV does not read: **Read tag** → **Fix**.

## Change the route list

The list comes from `profiles/agv1_kim.json`. After changing tag numbers in the profile:

```
python3 tools/flipper_agv_tag/make_route_tags.py
```

and rebuild.

## Build

Copy this folder to `applications_user/agv_tag` of the Unleashed firmware source (tag `unlshd-097`) and run
`./fbt fap_agv_tag`; the app is `build/f7-firmware-C/.extapps/agv_tag.fap`.
