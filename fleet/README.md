# fleet/ — Goodyear main station: traffic, priority and dispatch for 3 AGVs

Pure Python 3.10, no ROS. Runs on the main station PC next to the MQTT broker. The AGVs never talk to
each other: each one reports its state over VDA 5050 3.0, and the station answers its zone requests and
sends it jobs.

**Rules (owner, 2026-12-21)**

1. **Traffic: RELEASE zones.** Every place where two AGVs can meet is a zone that one AGV holds at a time:
   the six station branches (BR-PAINT, BR-V1…V5), the seven merges (M-…) and the spur crossing (XJ1).
   The AGV asks before the zone, stops at its edge until GRANTED, and lets go once its tail is out
   (the vehicle side, `amr_line/zones.py`, contract v1.6 section 13). Between zones the AGVs keep their
   distance with the scanner.
2. **Priority at a zone: main line first, then first come.** An AGV leaving a branch waits for one on
   the main line; otherwise the oldest request wins.
3. **Calls: first called, first served.** A line calls once until it is served. The oldest call goes to
   the AGV at the front of the HOME queue (three slots in series: only the front one can leave), one AGV
   at a time.
4. **Runs on the main station PC**, with a web page for the operator.

| File | What |
|---|---|
| `zone_authority.py` | `ZoneAuthority`: grants, queues, releases, link-broken rule, operator clear / revoke, restart, deadlock watch |
| `dispatch.py` | `Dispatcher`: call queue, HOME queue, job tracking; `order()` builds the VDA 5050 order |
| `station.py` | The station program: MQTT (paho), persistence, web page and `status.json` |
| `station.example.json` | Its configuration |
| `goodyear.py` | The Goodyear layout: edges, 10 job routes, docks, zones, VDA zone ids, approach (main / branch) |
| `zone_sim.py` | 3 virtual AGVs run through the real `ZoneAuthority` and `Dispatcher` on state messages |
| `test_station.py` | 24 checks: arbitration, priority, link rules, operator actions, dispatch, the node, a 4 h run |
| `traffic.py`, `sim.py`, `vda_release.py`, `test_fleet.py` | The earlier section-lock design (2026-12-04), kept for comparison; needs order updates on the AGV |

```
python3 -m fleet.test_station                 # from the repo root; no pytest needed
python3 -m fleet.zone_sim                     # 21 h, 0.7 m/s, 12-tyre lorries, 3 seeds
python3 -m fleet.zone_sim --v 0.5 --cap 16
pip install paho-mqtt
python3 -m fleet.station --config fleet/station.example.json   # page: http://<station>:8090/
```

## The station program

- **Topics** `vda5050/v3/<manufacturer>/<serial>/…`: reads `state` and `connection`; writes `responses`
  (zone grants) and `order` (jobs).
- **`send_orders` is false by default.** The station then dispatches and logs each job as "[not sent]".
  Turn it on only after vehicle work V4 below; until then the AGV refuses Goodyear orders.
- **Web page**:
  - Shows each AGV (last heard, link, order, last node, errors) and the HOME queue (editable, front first).
  - Has a call button for every line and lists open calls and running jobs.
  - Shows each zone's holder, plus waiting requests with their approach.
  - Has Clear / Revoke buttons that need "checked on the floor" ticked, and the log.
  - `GET /status.json` gives the same data as JSON.
- **Saved** in `state_dir/station.json` on every change: zone holders, open calls, the HOME queue,
  running jobs. After a restart it waits 3 s for the AGVs' states before granting anything (13.9).
- **Link rules** (13.5): after a station reconnect, an AGV restart (headerId went back) or 60 s without
  a state, a zone that the AGV stops listing is "release unconfirmed" until the operator clears it.
- **Revoke** is refused while the holder is online and not listing the zone as GRANTED. For an offline
  holder it is refused until the holder has been offline for more than 60 s.
- **Two AGVs listing GRANTED for one zone** (after a restart): CRITICAL, nothing is granted or sent until
  the operator resolves it.
- Checked against a real MQTT broker (amqtt) with fake AGVs on 2026-12-21: grant, queue, order, page.

## Simulated, 21 h, 3 AGVs on zones (2026-12-21)

The jobs are the proposal's: hook at HOME 30 s, swap at the line 60 s, paint drop 20 s. "Late" means
the line called again before its last call was served.

| | jobs | late calls | AGV busy | call → back home (mean / p95) | zone-gate wait | violations / deadlocks |
|---|---|---|---|---|---|---|
| 0.7 m/s, 12-tyre | 560–565 of 573–575 | 5–9 | 97% | 9.3 / 13.5 min | 0.11 min/job | 0 / 0 |
| 0.5 m/s, 12-tyre (proposal) | 464 of 573 | 104 | 99% | 14.1 / 20.6 min | 0.10 min/job | 0 / 0 |
| 0.5 m/s, 16-tyre | 428 of 433 | 1 | 94% | 10.5 / 15.3 min | 0.10 min/job | 0 / 0 |

Traffic costs little: about 0.1 min per job at zone gates and less behind other trains. The limit is
fleet capacity. At 0.7 m/s with 12-tyre lorries the three AGVs are 97% busy and about 1.5% of calls
come late. 16-tyre lorries give margin.

## Vehicle work before the station drives the AGVs

| # | Where | What |
|---|---|---|
| V1 | profiles | `station.zone_set_id` = `GOODYEAR-TRAFFIC-1` (the setting exists) |
| V2 | `amr_line/trip_route.release_zones` | Allow a stop inside a **branch** zone. Today a stop inside a zone is refused, so BR-PAINT and BR-V1…V5 (dock inside) cannot be used |
| V3 | `amr_line` zone release | Goodyear AGVs come home empty: the zone before HOME must be released when the tail is out, not after an operator "trolleys off" at HOME (site-103 rule) |
| V4 | `amr_station/vda_order.py` + a Goodyear mission | Accept the Goodyear order HOME → DOCK-<line> → PAINT → HOME with `hookLorry` / `swapLorry` / `dropLorry`; today only site-103 shapes pass |
| V5 | HOME | Three slots in series: the order ends when the AGV joins the queue (`lastNodeId` HOME, no node left); it then moves up by itself and reports `driving` while it does |
| V6 | maps | Draw each zone polygon with the ids of `goodyear.vda_zones()` on every AGV's map (within 0.10 m of each other) |

## Assumptions to check on site

- **Geometry**: `goodyear.POINTS` was traced from the proposal drawing (0.064 m/px). Replace it with
  coordinates from the site map; the zone ids and routes do not change.
- **Pull-ins** must hold the whole train (5.3 m + 0.4 m) clear of the main line. The traced pull-ins are
  6.0–6.2 m: just enough.
- **The empty lorry** is taken at the front HOME slot from a lane beside it. The simulation assumes the
  lorry joins the lane only as the AGV pulls it out, so it never overlaps the AGV queued behind.
- **Following on the main line** relies on the scanner (stop behind the train ahead, then resume). A
  warning field that slows the AGV first makes this smoother.
- **Not modelled**: people and forklifts, charging, slow-downs in curves, a breakdown on the main line
  (needs a manual recovery procedure), Wi-Fi drops.
