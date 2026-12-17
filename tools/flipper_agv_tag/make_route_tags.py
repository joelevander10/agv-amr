#!/usr/bin/env python3
"""Regenerate agv_route_tags.h from profiles/agv1_kim.json (run after changing tag numbers)."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
p = json.load(open(os.path.join(HERE, "..", "..", "profiles", "agv1_kim.json")))
names = p["cabang_names"]
seq = {s["name"]: s for s in p["sequences"]}
tag = lambda n: seq[n]["trigger"]["rfid_tag"]
rows = [(tag("speed_zone_slow"), "SLOW zone"), (tag("medium_curve"), "MEDIUM curve"),
        (tag("speed_zone_medium"), "MEDIUM zone"), (tag("speed_zone_high"), "HIGH zone")]
rows += [(tag(f"fork_to_point{i}"), f"Fork {i} {names[f'point_{i}']}") for i in range(1, 13)]
rows += [(tag(f"branch_medium_point{i}"), f"Line {i} {names[f'point_{i}']}") for i in range(1, 13)]
rows += [(tag("track_right_BA"), "Right track"), (tag("fork_merge_revert"), "Left track (merge)"),
         (tag("branch_exit_lidar_area"), "Branch exit"), (tag("straight_zone_start"), "Straight start"),
         (tag("straight_zone_end"), "Straight end"),
         (tag("trolley_load_00"), "Station 0 (trolley)"), (tag("trolley_load_01"), "Station 1 (trolley)"),
         (tag("trolley_load_02"), "Station 2 (trolley)"),
         (tag("checkpoint_stop"), "Checkpoint 4 s"), (tag("homepost_stop"), "Homepost")]
# VDA 5050 traffic tags (no sequence; nodes of fleet-manager orders, README 11b)
rows += [(f"00E{i:X}", f"Wait branch {i}") for i in range(1, 13)]
rows += [(f"01E{i:X}", f"Wait main {i}") for i in range(1, 13)]
rows += [(f"00F{i:X}", f"Exit merge {i}") for i in range(1, 13)]
out = ["// Generated from profiles/agv1_kim.json (AGV1 KIM2A) - route tags", "#pragma once", "#include <stdint.h>", "",
       "typedef struct {", "    uint16_t id;", "    const char* name;", "} AgvRouteTag;", "",
       "static const AgvRouteTag agv_route_tags[] = {"]
out += [f'    {{0x{t}, "{n}"}},' for t, n in rows]
out += ["};", "", "#define AGV_ROUTE_TAG_COUNT (sizeof(agv_route_tags) / sizeof(agv_route_tags[0]))", ""]
open(os.path.join(HERE, "agv_route_tags.h"), "w").write("\n".join(out))
print(f"{len(rows)} route tags written")
