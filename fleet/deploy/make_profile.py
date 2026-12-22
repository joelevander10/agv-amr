"""Prepare the profile of one Goodyear AGV: profiles/agv-0N.json for unit N.

    python3 -m fleet.deploy.make_profile --unit 3 --can-serial 2087327F5548

Unit 1 and 2 have a profile already: it is changed in place. Unit 3 is copied from agv-01. What it sets:
  * profile_name, station.serial_number (agvN) and can.adapter_serial (this unit's CANable);
  * a safe first start: tape_loc.live, station.enabled and station.no_trolley_run off, so nothing leaves
    HOME without a physical Start. Turn them on later, on purpose (manual section 7);
  * station.zone_set_id GOODYEAR-TRAFFIC-1, the zone set of fleet/goodyear.py;
  * tape_loc.site_mission goodyear (missions/goodyear.json: every line), its shadow circuit C-SPUR.
Everything else (gains, MLS polarity, horn outputs, geometry) stays as in the source profile and must be
checked on the vehicle. The result is validated by loading it; a bad value leaves the old file in place.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ZONE_SET_ID = "GOODYEAR-TRAFFIC-1"


def _set(text, block, key, value):
    """Set one key of a top-level block (None: the top level) in the profile's text, keeping its layout."""
    start, end = 0, len(text)
    if block:
        m = re.search(rf'^    "{block}": \{{$', text, re.M) or re.search(rf'"{block}": \{{', text)
        start = m.end()
        end = text.index("}", start)
    part = text[start:end]
    new = json.dumps(value)
    out, n = re.subn(rf'("{key}": )("[^"]*"|\[[^\]]*\]|[^,\n}}]+)', lambda m: m.group(1) + new, part, count=1)
    if not n:  # an optional key the source does not have yet: first in its block
        indent = re.match(r"\s*", part).group(0)
        out = f'{indent}"{key}": {new},' + part
    return text[:start] + out + text[end:]


def prepare(text, unit, serial):
    for block, key, value in (
        (None, "profile_name", f"agv-{unit:02d}"),
        ("can", "adapter_serial", serial),
        ("tape_loc", "live", False),
        ("tape_loc", "site_mission", "goodyear"),
        ("tape_loc", "site_groups", []),
        ("tape_loc", "shadow_circuit", "C-SPUR"),
        ("station", "enabled", False),
        ("station", "no_trolley_run", False),
        ("station", "serial_number", f"agv{unit}"),
        ("station", "zone_set_id", ZONE_SET_ID),
    ):
        text = _set(text, block, key, value)
    json.loads(text)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unit", type=int, required=True, choices=range(1, 100), metavar="N")
    ap.add_argument("--can-serial", required=True, help="USB serial of this unit's CANable")
    ap.add_argument("--profiles", default=os.path.join(ROOT, "profiles"))
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9]{4,32}", a.can_serial):
        ap.error("the CANable serial is 4 to 32 letters and digits")
    path = os.path.join(a.profiles, f"agv-{a.unit:02d}.json")
    src = path if os.path.exists(path) else os.path.join(a.profiles, "agv-01.json")
    with open(src) as fh:
        new = prepare(fh.read(), a.unit, a.can_serial)
    old = open(path).read() if os.path.exists(path) else None
    with open(path, "w") as fh:
        fh.write(new)
    env = dict(os.environ, AGV_PROFILE=f"agv-{a.unit:02d}", PYTHONPATH=os.path.dirname(a.profiles))
    r = subprocess.run(
        [sys.executable, "-c", "from agv_core import config; print(config.PROFILE_NAME)"],
        env=env, cwd=os.path.dirname(a.profiles), capture_output=True, text=True,
    )  # fmt: skip
    if r.returncode != 0:
        if old is None:
            os.remove(path)
        else:
            with open(path, "w") as fh:
                fh.write(old)
        print(r.stderr.strip().splitlines()[-1], file=sys.stderr)
        sys.exit(f"{path} did not validate: nothing changed")
    print(f"{path} ready (from {os.path.basename(src)}): station serial agv{a.unit}, CANable {a.can_serial}")
    print("first-start settings: tape_loc.live, station.enabled, station.no_trolley_run are off")


if __name__ == "__main__":
    main()
