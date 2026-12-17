# fleet/ — main-station traffic manager (Goodyear, 3 AGVs)

Pure Python 3.10, standard library only, no ROS. It runs on the main station PC, next to the MQTT
broker. The AGVs never talk to each other: each one reports where it is, and the main station
tells each one how far it may drive.

| File | What |
|---|---|
| `traffic.py` | `TrafficManager`: section locks, lookahead release, zones, stops, priority, fail-safe, deadlock watch |
| `goodyear.py` | The Goodyear route graph: edges, 10 job routes, docks, zones, pull-in check |
| `vda_release.py` | Turns a grant (`until`, metres) into VDA 5050 `released` nodes/edges + `orderUpdateId` |
| `sim.py` | 3 virtual AGVs driven only through the manager API, with WiFi drops |
| `test_fleet.py` | 14 checks: the rules on small routes, the VDA release, the Goodyear site |

```
python3 -m fleet.test_fleet          # from the repo root; no pytest needed
python3 -m fleet.sim                 # 21 h, proposal assumptions (0.5 m/s, 12-tyre lorries)
python3 -m fleet.sim --v 0.7         # or --cap 16, --swap 120, --peak, --no-dropouts
```

## How the main station uses it

```python
tm = TrafficManager(goodyear.zones())
tm.add_agv("agv1", goodyear.home_route(), s, train, now)   # at start-up, from the AGV's state
tm.assign("agv1", goodyear.route("VMI3"), now)             # dispatcher: new job from the front home slot
# every VDA state message:
tm.update("agv1", s, now, train=5.3, loc_ok=True)          # s = metres along the current route
# every 0.2-0.5 s:
for agv, g in tm.step(now).items():                        # g.until: may drive to here
    order, changed = apply_release(order, node_s, g.until) # send as an order update when changed
tm.stop_done("agv1", now)                                  # hook / swap / paint drop finished
tm.deadlocks()                                             # empty on this layout; alarm if not
```

## Rules

1. A section (≤ 6 m on the main line) is held by one AGV.
2. Lock up to 18 m ahead, never past the next stop. While standing at a station, lock nothing new.
3. Merges and the spur crossing lock together with enough road after them for the whole train, so
   no AGV ever waits inside one. A station pull-in takes one AGV.
4. Release a section when the train's tail is 0.3 m past it.
5. At a merge, the AGV already on the main line goes first; then whoever waited longest.
6. Silent for 3 s, or bad localization: no new sections, release does not grow, locks stay.

## Simulated, 21 h, 3 AGVs, WiFi drops on (2026-12-04)

| | trips | AGV busy | call → arrive (mean / p95) | traffic wait | violations / deadlocks |
|---|---|---|---|---|---|
| 0.5 m/s, 12-tyre (proposal) | 452 of 573 | 100% | falls behind | 0.17 min/trip | 0 / 0 |
| 0.7 m/s, 12-tyre | 569 of 573 | 98% | 5.5 / 9.5 min | 0.16 min/trip | 0 / 0 |
| 0.5 m/s, 16-tyre | 429 of 433 | 96% | 5.4 / 9.7 min | 0.25 min/trip | 0 / 0 |

## Before it drives a vehicle

- **AGV side (`amr_station`)**: the branch is now based on gvievo-main (`991e8a7`, 2026-12-17). Two ways in:
  - *Order updates*: `vda_order.py` still refuses `orderUpdateId != 0` and treats every node as
    released. It must accept updates, stop at the last released node, and publish map position plus
    progress along the route in the VDA state.
  - *RELEASE zones* (new in gvievo-main, `amr_line/zones.py`, contract v1.6 section 13): the AGV
    already requests a zone, waits for GRANTED, and releases it. The traffic manager could act as the
    zone authority for the branch zones, the merges and the spur crossing, with no order-update change.
    Zone size is then fixed by the zone table, not by the 6 m sections.
  Station calling (MQTT) is enabled in the agv-01 profile of gvievo-main.
- **Geometry**: `goodyear.POINTS` was traced from the proposal drawing (0.064 m/px). Replace it
  with coordinates from the site map; the section ids, routes and zones do not change.
- **Pull-ins** must hold the whole train (5.3 m + 0.4 m) clear of the main line. The traced VMI
  and VMI5 pull-ins are 6.0–6.2 m: just enough. Check with the swept-area tool.
- **Not modelled**: people and forklifts, charging, slow-downs in curves, the exact place where the
  empty lorry is hooked at home, a breakdown on the main line (needs a manual recovery procedure).
- **Spur**: an AGV for B2/B3/B4/F2.5 that cannot enter the spur crossing waits on the down lane.
  If that shows up on site, reserve the spur at dispatch instead.
