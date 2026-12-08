# AGV KIM2A — Semi-trackless (tape + lidar map)

Branch **`agv-kim2a-st`**. It is today's `agv-kim2a` controller plus mapping and localisation.
The AGV **still steers on the magnetic tape** with the MGS1600, exactly as before. What is new:
the AGV also knows **where it is on a lidar map**, so every RFID decision (speed zones, the
12 lines, C-tags, trolley stations, homepost) can also be triggered by a **virtual tag** — a
position on the map — when the real tag is broken, missing or wet.

> **Status: first version, not yet run on the AGV.** The Python side is unit- and
> integration-tested (46 tests, `python3 -m pytest tests -q`). The ROS 2 sidecar's pure
> modules are tested; its nodes are written but have not been run on ROS here.
> **The LR-M020 Ethernet data protocol is not implemented** (Wonsor does not publish it):
> `localization/ros2_ws/src/kim2a_loc/kim2a_loc/lrm020.py` → `parse_frame()`.
> Until it is written, the sidecar runs with a simulated lidar (`lidar_mode:=fake`).

With `wheel_encoders.ENABLED` and `localization.ENABLED` both **false** (the default in
`profiles/agv1_kim.json`), this branch behaves exactly like `agv-kim2a`.

---

## 1. How it works

```
 ┌──────────────── KIM2A controller (Python, as today) ─────────────────┐
 │ MGS1600 + 2 wheel encoders (one CANable bus) ── tape following, PID   │
 │ RFID reader ──┐                                                      │
 │               ├─> rfid_processor ─> LocEngine.on_tag_event ─> SequenceEngine (profile sequences, unchanged)
 │ virtual tags ─┘        (teach twins from real reads, decide by mode)  │
 │ drivers/loc_udp.py: wheel odometry ──UDP──┐   ┌──UDP── map pose       │
 └───────────────────────────────────────────┼───┼───────────────────────┘
                                             v   │
 ┌──────────────── map sidecar (ROS 2 Jazzy, localization/) ────────────┐
 │ bridge_node: /odom_wheels, pose -> controller, homepost seed, health  │
 │ wit_imu_node: /imu/data (yaw rate, bias removed)                      │
 │ lrm020_node: /scan          ekf_node: odom -> base_footprint          │
 │ mapping: slam_toolbox       localization: map_server + AMCL           │
 └───────────────────────────────────────────────────────────────────────┘
```

* **The controller stays the owner of all hardware it owns today.** The two new wheel
  encoders are read by the same CAN reader as the MGS1600 (`drivers/can_mgs1600.py`).
  The sidecar owns only the lidar's data port and the IMU.
* **Virtual tags are taught automatically.** Every real RFID read made while the map
  position is READY and the AGV is moving adds a sample (the AGV's map pose at that moment)
  to that tag's *twin*. After `TAG_MIN_PASSES` (3) samples within `TAG_MAX_SPREAD_M`
  (10 cm) the twin is **ready**. A tag read in both directions gets two twins.
* **A twin fires** once per pass, when the AGV crosses its spot along the twin's heading,
  within `TAG_LATERAL_M` (0.3 m) sideways and `TAG_HEADING_DEG` (30°). The event goes into
  the same queue as a real read, so the **profile's sequences do not change**.
* **Modes** (`localization.MODE`, and live on the LOC page):

  | Mode | What acts |
  |---|---|
  | `off` | RFID only; the map is ignored (twins are still taught) |
  | `shadow` | RFID decides; virtual fires are only logged and compared — **start here** |
  | `backup` | Whichever comes first acts; the second within `DEDUPE_S` is dropped |
  | `live` | The twin decides for every ready tag; a real read acts only if its twin is not ready **or the map is not READY** |

* **A lost map never stops the AGV.** The sidecar is not watched by the safety watchdog.
  With the map not READY, twins do not fire and real tags act in every mode.

## 2. Hardware needed

| Part | Notes |
|---|---|
| Wonsor LR-M020 | Fields stay on DI12–15 as today. Its **Ethernet data port** feeds the sidecar. |
| 2 × CANopen absolute encoder on the wheel shafts | Same type as AMR New Gen (8192 counts/rev). **Node ids 2 and 3** (6 = MGS1600, 1 = the old calibration encoder). **Bit rate 500 kbit/s** — the CANable bus runs at the MGS1600's rate (`can_sensor.BITRATE`), *not* 125 kbit/s. TPDO1 = position 0x6004, event timer 10–20 ms. |
| WitMotion IMU (USB serial) | As on AMR New Gen. Flat, on the axle centre-line. udev rule: `localization/99-kim2a.rules`. |
| AGV PC | Ubuntu 24.04 for ROS 2 Jazzy (the controller itself runs as today). |

> The conversion guide (AGV-KIM2A-ST-001, ed. 0.1) says the CAN bus runs at 125 kbit/s:
> that is the old calibration encoder's rate. The MGS1600 bus is **500 kbit/s** (code:
> `drivers/can_mgs1600.py`). Configure the wheel encoders for 500 kbit/s.

## 3. Install

On the AGV PC, in the repository (branch `agv-kim2a-st`):

```bash
pip install -r requirements.txt            # controller, as before
bash localization/install.sh               # ROS 2 Jazzy + sidecar packages, builds localization/ros2_ws
echo 'source /opt/ros/jazzy/setup.bash && source ~/agv-kim2a-controller/localization/ros2_ws/install/setup.bash' >> ~/.bashrc
sudo cp localization/99-kim2a.rules /etc/udev/rules.d/   # edit the IMU ids first
```

Edit `localization/ros2_ws/src/kim2a_loc/config/vehicle.yaml` (lidar position and yaw,
lidar IP/port, IMU port) and rebuild (`colcon build --symlink-install` in `localization/ros2_ws`).

### Desk test (no AGV, no lidar)

```bash
ros2 launch kim2a_loc mapping.launch.py lidar_mode:=fake
python3 localization/tools/fake_controller.py --laps 2      # plays the controller, prints poses
ros2 run nav2_map_server map_saver_cli -f /tmp/fakehall
ros2 launch kim2a_loc localization.launch.py map:=/tmp/fakehall.yaml lidar_mode:=fake
python3 localization/tools/fake_controller.py --at-home --laps 1   # expect CHECKING -> READY
```

## 4. Commissioning (order matters)

Follow the calibration chapter of the conversion guide; in this code:

1. **Encoders** — `wheel_encoders.ENABLED: true`, restart. LOC page → *Wheel encoders*:
   push the AGV forward: both speeds positive (else `INVERT_*`). Straight run → `WHEEL_SCALE_*`.
2. **IMU** — turn left: positive yaw rate (else `gyro_sign: -1` in vehicle.yaml).
3. **Lidar** — measure `laser.x/y/z/yaw_deg`; write `parse_frame()` (see §6); `laser.mode: udp|tcp`.
4. **Survey** — start **at the homepost** (the map origin becomes the homepost):
   `ros2 launch kim2a_loc mapping.launch.py`, drive the whole route and every line slowly,
   back to the homepost; save: `ros2 run nav2_map_server map_saver_cli -f localization/maps/kim2a_route`.
5. **Localise** — `ros2 launch kim2a_loc localization.launch.py map:=localization/maps/kim2a_route.yaml`
   (or the systemd unit `localization/kim2a-loc.service`). Profile: `localization.ENABLED: true`,
   `MODE: shadow`. On the LOC page press **AT HOMEPOST** → state CHECKING → READY.
   Then **SET HOMEPOST HERE** to store the exact homepost pose.
6. **Shadow** — run normal production loops. Twins teach themselves; the LOC page shows each
   tag's passes, spread and **shadow error** (map position at each real read). Exit when every
   tag is ready and the worst shadow error stays within ±50 mm over 50 loops.
7. **Backup**, then **live** — `MODE: backup` for a while (the log shows which source came
   first), then `live`. Keep the RFID reader connected: it keeps teaching and is the fallback.

A new or edited map gets a **new file name**: twins and the homepost pose are stored per map
name, and the controller switches twins off when the map name changes (LOC page → CLEAR ALL,
then teach again in shadow).

## 5. Files

| File | What |
|---|---|
| `core/virtual_tags.py` | Twins, teaching, trigger, arbiter (modes), shadow statistics — pure |
| `core/wheel_odom.py` | Wheel encoder decode, unwrap, invert/scale — pure |
| `core/loc_link.py` | UDP message format (identical copy in the sidecar package) |
| `drivers/loc_udp.py` | `LocEngine` + the UDP task |
| `drivers/can_mgs1600.py` | Now also reads the wheel encoders; bit rate from the profile |
| `rfid_processor.py` | Real and virtual tags through `LocEngine.on_tag_event` |
| `app/app.py`, `app/templates/localization.html` | `/loc` page and `/api/loc*` |
| `profiles/agv1_kim.json` | `can_sensor.BITRATE`, `wheel_encoders`, `localization` blocks (both off) |
| `localization/ros2_ws/src/kim2a_loc/` | The ROS 2 sidecar (nodes, launch, config) |
| `localization/tools/fake_controller.py` | Desk test |
| `tests/` | 46 tests, no hardware, no ROS |

Data on the AGV (not in git): `data/virtual_tags_<AGV_ID>.json` (twins),
`localization/maps/*.pgm|yaml`, `localization/maps/home_poses.json`.

## 6. Open items

* **LR-M020 parser** — `lrm020.parse_frame()`. Record real traffic first:
  `ros2 run kim2a_loc lrm020_node --ros-args -p mode:=capture -p port:=<data port>`
  (writes `/tmp/lrm020_capture.bin`), then write the parser and a test from that capture.
* **Localisation health** judges AMCL by its covariance only. If READY proves optimistic on
  site, port the scan-fit check from AMR New Gen (`amr-slam`: `amr_localization` localization monitor).
* **AGV2** has no lidar or wheel encoders yet: keep both blocks disabled in `agv2_kim.json`.
* Untested on hardware: the encoder TPDO layout (`POSITION_BYTES`), the sidecar on ROS 2.

## 7. Rollback

Set `localization.ENABLED` and `wheel_encoders.ENABLED` to `false` and restart the controller:
it is then today's controller. Or switch the AGV back to branch `agv-kim2a`.
