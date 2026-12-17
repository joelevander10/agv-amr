# AMR QR (AMR New Gen): SLAM navigation software

This is the control software for **AMR New Gen**, the AMR QR vehicle. It is a differential-drive autonomous mobile robot that drives routes on a lidar map (SLAM). It runs on **Ubuntu 24.04 + ROS 2 Jazzy**, with vehicle profile **`amr-qr-01`**.

> **Branch:** this README belongs to the **`amr-slam`** branch of `joelevander10/agv-amr`. The other branches (`main`, `agv-kim2a`, `agv-kayaba`) are different vehicles. **Never merge `main` into `amr-slam`.**

> **Branch `amr-wonsor` (trial, 2026-12-17):** the Wonsor LR-S005 lidar in place of the nanoScan3 —
> `AMR_LIDAR_MODEL=wonsor` in `deploy/amr.env`. Read [amr_ws/WONSOR_TRIAL.md](amr_ws/WONSOR_TRIAL.md)
> first; everything else below is as on `amr-slam`.

This one page takes you from an empty PC to a vehicle running routes. Deeper detail is in these documents:

| Document | What it covers |
|---|---|
| [amr_ws/INSTALL_AMR_QR.md](amr_ws/INSTALL_AMR_QR.md) | Installation, step by step, with every check |
| [amr_ws/OPERATE_AMR_QR.md](amr_ws/OPERATE_AMR_QR.md) | Daily operation, page by page (the reference for operators) |
| [amr_ws/AMR_QR.md](amr_ws/AMR_QR.md) | Design notes (Indonesian): how the AMR QR differs from gvievo-01, limits and risks |
| [amr_ws/RUNBOOK.md](amr_ws/RUNBOOK.md) | Every alarm code and how it is cleared; service, rollback, power-loss hardening |
| [manuals/operator-manual/](manuals/operator-manual/) | **Printed operator manual** (PDF, English + Bahasa Indonesia), with screenshots and diagrams |
| [documentation/GVIEVO-01.md](documentation/GVIEVO-01.md) | The base platform gvievo-01 (`agv-01`) that this code grew from |

---

## Contents

1. [What the AMR does](#1-what-the-amr-does)
2. [Hardware](#2-hardware)
3. [Safety: read this first](#3-safety-read-this-first)
4. [How the software works](#4-how-the-software-works)
5. [Install from zero](#5-install-from-zero)
6. [Commissioning (first power-up on a new or rebuilt vehicle)](#6-commissioning)
7. [Updating the robot](#7-updating-the-robot)
8. [Operating the AMR](#8-operating-the-amr)
9. [Configuration](#9-configuration)
10. [Files, logs and data on the robot](#10-files-logs-and-data-on-the-robot)
11. [Troubleshooting](#11-troubleshooting)
12. [Development](#12-development)

---

## 1. What the AMR does

The AMR drives **routes drawn on a lidar map**. There is no tape, QR code or RFID on the floor. One **main route** leaves the **homepost (HP)**. Four **POS routes** branch off it, each to its own stop point. At a stop point the AMR waits for the operator, then drives back to the homepost.

| Function | Short description |
|---|---|
| **Mapping (SLAM)** | Drive or push the AMR around the area. slam_toolbox builds the map. It is saved as an immutable revision (`<map> rev N`). |
| **Continue mapping** | Add a new area to a saved map, in the same coordinates. |
| **Edit areas** | Remove noise, paint static obstacles, mark **dynamic areas** (trolleys, pallets), paint free or unknown. Also rotate the map and re-map a changed box. |
| **Changes seen during runs** | While routes run, the AMR records where the map no longer fits. It suggests "mark dynamic" or "re-map". |
| **Carry-over** | Every map edit makes a new revision. Routes and missions are copied to it and checked again automatically. |
| **Route editor** | Straights, turns in place, arcs (R ≥ 1 m), short reverse, **Wait** steps and **Go home**. Also a measure tool, slow zones, speed waypoints and per-curve speed. |
| **POS routes** | 4 stop points (`pos1`…`pos4`) on one shared main route. Built with one click; the default is a **sideways** S-curve with no rotation. |
| **Missions** | A saved route compiled for one map revision. Started with START, the Run page, the **Go to POS n** buttons or the keypad F1–F4. |
| **Localisation** | AMCL on the map, checked continuously against the scan. Small jumps are verified. If localisation is lost during a run, the AMR relocalises itself up to 3 times. |
| **Smooth motion** | S-curve speed profiles (acceleration and jerk limited). Slows before arcs, slow zones and stops, and comes into the homepost slowly. |
| **Safety-field handling** | nanoScan3 warning field: half speed. Protective field: stop, then resume automatically. E-stop: hold, then continue with START. |
| **Continue a stopped route** | After an Abort or FAULT (also after a power cut), restart from the step where it stopped. |
| **Cycle time** | HP → stop, time at the stop, and stop → HP for every run, with averages per POS and a CSV download. |
| **Start-up map** | After power-on the AMR switches on its default map by itself. |
| **Web HMI** | A browser on port **5001**. Operator view: Home, Run, Manual, Alarms. Engineer view (PIN) adds Maps, Routes, Monitor, I/O, Params and Blind run. |
| **USB keypad** | Drive by hand (WASD), START/STOP/AUTO, a software E-stop, and F1–F4 = Go to POS 1–4. |
| **Diagnostics** | Localisation-loss reports with "Show on map", run summaries, an event log, a Save report bundle, and live wheel and encoder readouts. |

---

## 2. Hardware

| Part | Model / detail | Connection |
|---|---|---|
| PC | Mini-PC, Ubuntu 24.04, user **`amrslam`** | – |
| Drive motors | 2 × BLDC, 400 W, gearbox 1:30, wheel Ø 181 mm, analog BLDC drivers | 0–10 V speed + FWD/REV/BRAKE coils |
| Analog output | **CKDA08ETH** (speed voltage, ch0 right / ch1 left) | Modbus TCP **192.168.1.30** |
| Digital I/O | **CK5162E** (16 DI / 16 DO) | Modbus TCP **192.168.1.40** |
| Wheel encoders | CANopen absolute encoders on the wheel shafts, node 1 (left) and node 2 (right), 8192 counts/rev | USB-CAN adapter → `can0` at **125 kbit/s** (`/dev/amr_can`) |
| IMU | WitMotion, serial, 115200 baud, frame 0x52 (gyro rate only) | `/dev/amr_imu` |
| Lidar | **SICK nanoScan3** (safety scanner, its own field set) | Ethernet **192.168.3.2**, PC **192.168.3.10** |
| Panel | E-stop (NC, DI0), **START** (DI1), **STOP** (DI2). No selector switch: AUTO/MANUAL is a *virtual* selector | CK5162E |
| Keypad (optional) | USB wireless keypad ("XING WEI"), same keys as the KIM2A | USB |
| Body | 1.18 m long × 0.675 m wide; lidar 0.81 m ahead of the wheel axle | – |

**Digital outputs (CK5162E):** DO1 R-FWD, DO2 R-REV, DO3 R-BRAKE, DO4 L-FWD, DO5 L-REV, DO6 L-BRAKE.

**Speeds:**

| | Speed |
|---|---|
| Top speed (3000 rpm motor, 10 V) | 0.94 m/s |
| Route straights | **0.70 m/s** |
| Arcs and Go home | **0.40 m/s** |
| Reverse | 0.30 m/s |
| Spins | 0.37 rad/s |
| Last 1.5 m into the homepost | 0.25 m/s |
| Manual jog | web 0.10–0.40 m/s; keypad 0.50 m/s |

---

## 3. Safety: read this first

- **The web UI has no login for driving.** Anyone who can reach port 5001 can see the vehicle and use the operator pages. Keep it on a trusted network. The engineer PIN only hides engineering pages; it is not security.
- **The software is not a safety system.** The software reads the E-stop (DI0) over Modbus. A hung PC or a lost Modbus link must not be the only way to stop the vehicle. **The E-stop and the nanoScan3 OSSD outputs must cut motor power or enable in hardware** (through a safety relay). Test it: pull the I/O module's LAN cable while the wheels turn; the motors must stop.
- **The analog module keeps its last voltage** if the PC dies in the middle of a move. Set the modules' "communication lost → outputs off" option if they have one. Always stop the service (`sudo systemctl stop amr.service`) before cutting the PC's power.
- **Motion needs a person.** Nothing the web does starts a run by itself:
  - in MANUAL, a jog key must be held;
  - in AUTO, **START** must be pressed, then there is a 2 s pre-move warning.

  There are two exceptions. **Continue** on the Run page releases a route that is already WAITING. **Go to POS n** / F1–F4 starts a POS mission, in AUTO only.
- **Stopping distance** grows with the square of the speed: about 0.3 m at 0.5 m/s, **about 0.6 m at 0.7 m/s**, and about 0.7 m at 0.8 m/s. The nanoScan3 **red (protective) field must be about 1.0 m** and the yellow (warning, half speed) field about 1.8 m at route speed. Measure it after any field change.
- **Reverse is blind.** The scanner does not see behind the AMR. Reverse steps are limited to 2 m and 0.30 m/s.
- **A stopped AMR can move off again by itself:** after a lidar stop clears, or after an automatic relocalisation. Keep clear of an AMR in AUTO.
- **Load:** tested up to about 50 kg. Before carrying more (planned up to about 300 kg), step up 100 → 200 → 300 kg and re-measure the stopping distance, wheel slip and the homepost accuracy at each step.

---

## 4. How the software works

### 4.1 Processes

Everything runs as **one systemd service, `amr.service`**:

```
amr.service
 └─ deploy/amr-supervisor.sh  →  amr_bringup supervisor_node   (mode FSM, leases, start-up map, watchdog)
      ├─ base layer  (always on)  base.launch.py
      │    ├─ qr_base_node        the only owner of the I/O modules, CAN encoders, IMU and keypad
      │    ├─ cmd_mux_kinematics  picks manual jog OR route commands, by the current lease
      │    ├─ diff_drive_odom     wheel odometry
      │    ├─ imu_bias_node       gyro bias removal
      │    ├─ scan_gate_node      scan health check (/scan_gated)
      │    └─ ekf_node            robot_localization: wheels + gyro → /odom
      ├─ scanner     scanner.launch.py   nanoScan3 driver: /scan + /output_paths (field states)
      ├─ mode layer  (one at a time)
      │    ├─ MAPPING     mapping_layer.launch.py     slam_toolbox + mapping_session_node
      │    └─ NAVIGATION  navigation_layer.launch.py  map_server, AMCL, localization_monitor,
      │                                               pose_smoother, Nav2 (RPP), route_executor_node
      └─ web            amr_web (Flask, port 5001) + its ROS adapter
```

**Modes** (Home → Mode): `IDLE` → `MAPPING` (a survey) or `NAVIGATION` (a map active, routes can run). Mode changes are refused while a run is active.

**Run states** (Run page): `IDLE` → `READY` (mission loaded) → `EXECUTING`. From there:

| State | Meaning |
|---|---|
| `WAITING` | At a wait step |
| `BLOCKED` | E-stop, lidar field, path blocked or relocalising |
| `PAUSED` | Paused from the web |
| `DONE` | Finished |
| `FAULT` | A fault ended the run |

**Localisation states:**

| State | Meaning |
|---|---|
| `–` | No map active |
| `CHECKING` | Initial pose set, not yet confirmed |
| `READY` | Confirmed; routes may run |
| `LOST` | Position no longer trusted |

### 4.2 Who may move the vehicle

| Input | In MANUAL | In AUTO |
|---|---|---|
| **START** | Switch to AUTO (nothing moves) | Start or resume the loaded route |
| **STOP** | Reset (acknowledge a route FAULT) | Back to MANUAL; a running route is aborted |
| **E-stop** | 0 V, brakes on | Same; the run goes BLOCKED, continue with START after release |

- After power-up the vehicle is always in **MANUAL**.
- A button already held at boot does nothing until it is released (anti tie-down).
- The supervisor grants **one lease** at a time (manual or autonomous). The command mux only passes commands from the source the lease allows.

**Drive power:**

| Situation | Drives |
|---|---|
| MANUAL | **armed** (powered, brakes on while still) |
| AUTO, idle | **standby** (0 V, brakes held). Normal, not a fault. |
| AUTO run | Powers up during the 2 s pre-move warning |
| **Push mode** (Manual page) | Brakes released so the vehicle can be pushed by hand |

### 4.3 A route run, step by step

1. The route (a list of steps) is **compiled** for one map revision into a **mission**. Missions are bound to the map's sha256, so a mission can never run on a map it was not checked on.
2. **START**:
   - the start gate checks the AMR is within **0.20 m / 10°** of the route start;
   - 2 s pre-move warning;
   - the executor drives each step: straights and arcs through Nav2 RPP, spins in place;
   - consecutive straights and arcs are one continuous move with no stop.
3. **Speed** follows S-curve profiles: start 0.2 m/s², braking 0.25 m/s², jerk 0.4 m/s³. Braking for a stop begins about 1.2 m before it at 0.7 m/s.
4. **At the end of each step** the position is verified (≤ 0.20 m / 8°). Otherwise `EXEC_ENDPOINT_MISSED`.
5. **The localisation monitor** watches AMCL against the scan:
   - a correction over 0.20 m / 5° is a `LOC_JUMP`;
   - unless it is ≤ 0.30 m and the scan fits ≥ 75 % before and after, in which case it is logged as `LOC_CORRECTED` and the run continues (inside a **tolerance zone**: ≤ 0.40 m / 8° with ≥ 45 %);
   - beams that end in grey (never-mapped) area do not count against the fit;
   - on a loss, the AMR stops, relocalises itself in place (up to 3 times per run) and continues.
6. **Corrections are worked in smoothly** while moving (`pose_smoother`), and taken at once at standstill.

---

## 5. Install from zero

Target: a fresh PC with **Ubuntu 24.04**, internet access, and a sudo user named **`amrslam`**. The service files use `/home/amrslam`. The code must live in **`~/agv_can`**.

Parts A–D move nothing. **Part E moves the wheels: put the vehicle on blocks first.**

### Part A: Base system

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y software-properties-common curl git unzip can-utils net-tools
sudo usermod -aG dialout,input $USER        # serial (IMU, CAN adapter) and the USB keypad
# locale (ROS needs UTF-8)
sudo apt install -y locales
sudo locale-gen en_US en_US.UTF-8
sudo update-locale LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
```
Log out and back in (or reboot) so the groups take effect.

### Part B: ROS 2 Jazzy and libraries

```bash
sudo add-apt-repository universe -y
export ROS_APT_SOURCE_VERSION=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F "tag_name" | awk -F\" '{print $4}')
curl -L -o /tmp/ros2-apt-source.deb "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.$(. /etc/os-release && echo $VERSION_CODENAME)_all.deb"
sudo dpkg -i /tmp/ros2-apt-source.deb
sudo apt update

sudo apt install -y ros-jazzy-ros-base ros-dev-tools \
  ros-jazzy-rmw-cyclonedds-cpp ros-jazzy-xacro ros-jazzy-robot-state-publisher \
  ros-jazzy-navigation2 ros-jazzy-slam-toolbox ros-jazzy-robot-localization \
  ros-jazzy-sick-safetyscanners2 \
  ros-jazzy-diagnostic-updater ros-jazzy-diagnostic-aggregator \
  ros-jazzy-teleop-twist-keyboard ros-jazzy-rosbag2-storage-mcap

sudo apt install -y python3-can python3-serial python3-flask python3-yaml python3-numpy \
  python3-pytest python3-evdev
pip install --break-system-packages "pymodbus>=3.10"
python3 -c "import pymodbus; print(pymodbus.__version__)"     # must be >= 3.10
```
Use `ros-base`, not `desktop`; the robot has no screen work to do. pymodbus must come from pip (≥ 3.10), because the apt version is too old.

### Part C: Get the code and build it

The repository is **private**, so log the robot in to GitHub once:
```bash
sudo apt install -y gh
gh auth login            # GitHub.com → HTTPS → log in with a browser or a token
```

Clone the **amr-slam** branch into `~/agv_can`:
```bash
cd ~
git clone -b amr-slam https://github.com/joelevander10/agv-amr.git agv_can
cd ~/agv_can && git branch --show-current          # amr-slam
```

Shell environment: append to `~/.bashrc`:
```bash
source /opt/ros/jazzy/setup.bash
export AGV_PROFILE=amr-qr-01
[ -f ~/agv_can/amr_ws/install/setup.bash ] && source ~/agv_can/amr_ws/install/setup.bash
source ~/agv_can/amr_ws/env/vehicle.sh      # ROS_DOMAIN_ID=10, CycloneDDS, PYTHONPATH for agv_core
```
```bash
source ~/.bashrc
echo $ROS_DISTRO $AGV_PROFILE $ROS_DOMAIN_ID       # jazzy amr-qr-01 10
python3 -c "from agv_core import config; print(config.PROFILE_NAME, config.PLATFORM)"   # amr-qr-01 qr_analog
```

Build:
```bash
cd ~/agv_can/amr_ws
colcon build --symlink-install
source install/setup.bash
```
**Always** use `--symlink-install`. A later `git pull` of Python, launch or web files then only needs a service restart.

Offline tests (no hardware needed):
```bash
cd ~/agv_can && python3 tests/run_all.py | tail -2          # 769 checks, all passed
```

### Part D: Hardware links (nothing moves)

1. **Stop the old QR controller** (Flask `app.py` on port 5050) and disable its autostart. `ss -ltn | grep 5050` must print nothing.
2. **I/O network** (the PC needs an address on 192.168.1.x):
   ```bash
   ping -c2 192.168.1.40      # CK5162E digital I/O
   ping -c2 192.168.1.30      # CKDA08ETH analog out
   ```
3. **Stable USB names.** Read the IDs, edit `amr_ws/deploy/qr/99-amr-qr.rules` to match, then install it:
   ```bash
   udevadm info -a -n /dev/ttyUSB0 | grep -m3 -E 'idVendor|idProduct|serial'   # IMU
   udevadm info -a -n /dev/ttyACM0 | grep -m3 -E 'idVendor|idProduct|serial'   # CAN adapter
   sudo cp ~/agv_can/amr_ws/deploy/qr/99-amr-qr.rules /etc/udev/rules.d/
   sudo udevadm control --reload && sudo udevadm trigger
   ls -l /dev/amr_imu /dev/amr_can
   ```
4. **CAN** as `can0`, 125 kbit/s:
   ```bash
   sudo cp ~/agv_can/amr_ws/deploy/qr/slcan-can0.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now slcan-can0
   ip -details link show can0          # UP, bitrate 125000
   ```
   If `can0` already exists without slcand (candleLight firmware), skip the service and use `sudo ip link set can0 up type can bitrate 125000`.
5. **Lidar network.** The scanner is on its own subnet. Give the PC port it is cabled to the address 192.168.3.10. Replace `enp1s0` with that port (see `ip link`):
   ```bash
   sudo tee /etc/netplan/70-amr-nanoscan3.yaml >/dev/null <<'NP'
   network:
     version: 2
     renderer: networkd
     ethernets:
       enp1s0:
         dhcp4: no
         addresses: [192.168.3.10/24]
         optional: true
   NP
   sudo chmod 600 /etc/netplan/70-amr-nanoscan3.yaml && sudo netplan apply
   ping -c2 192.168.3.2
   ```
   Do **not** copy `amr_ws/deploy/netplan/`. That is another vehicle's layout.
6. **Sensor checks** (read-only tools):

   | Command | Do this | Must see |
   |---|---|---|
   | `ros2 run amr_base qr_calibrate io` | Press E-stop, START, STOP one at a time | DI0 / DI1 / DI2 follow |
   | `ros2 run amr_base qr_calibrate enc` | Push the vehicle **forward** by hand | Both speeds **positive** (else flip `qr_base.enc_invert_<side>`) |
   | `ros2 run amr_base qr_calibrate imu` | Turn the vehicle **left** (CCW) | Frame `0x52`, ≥ 40 Hz, `wz` **positive** (else `qr_base.imu_gyro_sign: -1`) |

   IMU too slow? Run `ros2 run amr_base qr_calibrate imu-setup --rate 50 --baud 115200 --go`, then set `imu_baud` to 115200 and power-cycle the IMU.

### Part E: First motion (ON BLOCKS, drive wheels off the ground)

1. **Hardware safety first.** The E-stop must cut the drivers in hardware. Pulling the I/O LAN cable must stop the motors.
2. **Measure the feedforward**, then copy the printed `ff_motor_rpm_per_volt` / `ff_offset_v` into the profile:
   ```bash
   ros2 run amr_base qr_calibrate breakaway --wheel both --go
   ros2 run amr_base qr_calibrate ff --wheel both --go          # type YES when asked
   ros2 run amr_base qr_calibrate brake-off                     # if anything is ever left braked/driven
   ```
3. **First bring-up and wheel directions:**
   ```bash
   ros2 launch amr_bringup drivers.launch.py lidar:=false       # terminal 1
   ros2 topic echo /drives/status --once                         # terminal 2: operational: true
   ros2 run amr_base wasd_teleop                                 # terminal 3: HOLD W/A/S/D, slow
   ```
   - Forward must turn both wheels forward.
   - Left must turn the left wheel back and the right wheel forward.
   - A wrong sign latches the FAULT "turning AGAINST the command". Fix `vehicle.invert_*` / `qr_base.enc_invert_*`, restart, then clear it:
     ```bash
     ros2 service call /drives/ack_fault std_srvs/srv/Trigger
     ```

### Part F: Lidar and floor tests

1. `ros2 launch amr_bringup lidar.launch.py`. A box 2 m ahead must appear at **+x**, and a box to the left at **+y**. Otherwise correct `laser_yaw` / `laser_x` in `amr_description/config/vehicle.amr-qr-01.yaml`.
2. Measure the real overhangs. Update `footprint.amr-qr-01.yaml` and `chassis_x` together, then run:
   ```bash
   python3 -m pytest -q src/amr_description/test/test_vehicle.py
   ```
3. **Ground test** at 0.1 m/s: straight 1 m twice and reverse 1 m against a tape measure; turns of 90° and 180° both ways against the gyro. The target is ≤ 1 %. Otherwise correct `vehicle.track_m`, `wheel_dia_m` or `qr_base.wheel_scale_*`.

### Part G: Run it as a service

The deploy files are written for user `amrslam` and profile `amr-qr-01`. Don't edit them on the PC, or the next `git pull` will stop on them.

```bash
cd ~/agv_can/amr_ws/deploy
sudo ./install.sh                     # validates, installs amr.service + sysctl/journald drop-ins
sudo install -o root -g root -m 0440 amr-web.sudoers /etc/sudoers.d/amr-web && sudo visudo -c
sudo systemctl restart systemd-journald
sudo systemctl enable --now amr.service
journalctl -u amr.service -f
```

Open **`http://<robot-ip>:5001/`**. Home should show:

| Tile | Should read |
|---|---|
| Mode | `IDLE` |
| Selector | `MANUAL` |
| Drives | `ARMED` |

The sudoers file lets the web page's **Restart** button restart the service.

USB keypad check (service stopped): `ros2 run amr_base qr_keypad --list` must show the keypad as `USED`.

---

## 6. Commissioning

Do this on a new vehicle, and again after changing a motor, an encoder, a wheel, the lidar mount or the scanner fields. The order matters.

| # | Step | Condition | Pass when |
|---|---|---|---|
| 1 | `qr_calibrate io` | Parked | E-stop, START, STOP read correctly |
| 2 | `qr_calibrate enc`, push forward | Parked, brakes off | Both encoder speeds positive |
| 3 | `qr_calibrate imu`, turn CCW | Parked | `wz` positive, ≥ 40 Hz |
| 4 | Hardware stop test | – | E-stop and the scanner OSSD cut the drivers; pulling the I/O LAN cable stops the motors |
| 5 | `qr_calibrate breakaway` + `ff` | **On blocks** | Feedforward values copied into the profile |
| 6 | `drivers.launch.py lidar:=false` + teleop | **On blocks** | Wheel directions right, no AGAINST fault |
| 7 | Lidar orientation | Parked | Box ahead at +x, box left at +y, ±1 cm |
| 8 | Footprint | – | `test_vehicle.py` passes |
| 9 | Ground test | Floor | Odometry vs tape ≤ 1 %, gyro vs wheels ≤ 1 % |
| 10 | Scanner fields | Floor | Green / yellow / red read `[true,true]` / `[false,true]` / `[false,false]` on `/output_paths`; stopping distance at route speed measured and inside the red field |
| 11 | Map → route → run (§8) | Floor | 10 loops without a fault |

---

## 7. Updating the robot

Code changes are made in the repo, pushed to **`amr-slam`** on GitHub, then pulled on the robot.

```bash
# on the robot
sudo systemctl stop amr.service            # or make sure the AMR is in MANUAL and parked
cd ~/agv_can
git status --short                         # must be empty; local edits block the pull
git pull origin amr-slam
cd amr_ws
colcon build --symlink-install --packages-select amr_web amr_mission amr_bringup   # the packages that changed
source install/setup.bash
cd ~/agv_can && python3 tests/run_all.py | tail -2
sudo systemctl restart amr.service
```
Then, in the browser, press **Ctrl+Shift+R** (or **↻** at the top right) once so the new pages load.

- **Which packages to build:** the ones whose files changed (`git diff --stat HEAD@{1}` lists them). If unsure, build everything: `colcon build --symlink-install`.
- **A full clean build** (`rm -rf build install log` first) is needed after a pull that adds or removes a package, a node or a message.
- **`deploy/` changed** (`amr.service`, `amr.env`, sudoers): run Part G again.
- **Profile changed** (`profiles/amr-qr-01.json`): only a restart is needed. The profile is validated at start, and an unknown or bad key stops the service with a clear message in the journal.
- **Maps, routes, missions and settings are not in git.** They live in `~/amr_maps` and `~/.amr` and are kept across updates.

**Editing code directly on the robot** (by hand or with Claude Code): GitHub is **not** updated by itself. Commit and push from the robot, then pull on the development PC before editing there again:
```bash
cd ~/agv_can && git add -A && git commit -m "what changed" && git push origin amr-slam
```
Rule: **pull before you edit, push after you edit, and edit on one side at a time.**

**Rolling back** to an older version:
```bash
cd ~/agv_can
git log --oneline -10
git checkout <good-commit>               # detached: the robot runs that version
cd amr_ws
colcon build --symlink-install
sudo systemctl restart amr.service
```
Go back to the newest code with `git checkout amr-slam && git pull origin amr-slam`, then build and restart.

---

## 8. Operating the AMR

The full operator reference is [OPERATE_AMR_QR.md](amr_ws/OPERATE_AMR_QR.md) and the PDF manual. This section is the complete workflow in short.

### 8.1 Web pages

Open `http://<robot-ip>:5001/`. The engineer view needs `Op` in the header and the PIN (default **2809**, kept in `~/.amr/web.json`).

| Page | View | What it is for |
|---|---|---|
| **Home** | Operator | Mode and its reason, fault banner, **Return to idle**, **Recover** |
| **Run** | Operator | Map & pose (activate a map, set the initial pose, Confirm, start-up map); Mission (load, START status, Continue, Pause / Abort, **Go to POS 1–4**, stopped-route box, **Cycle time**); live map with FOLLOW |
| **Manual** | Operator | Jog pad, speed, **push mode** (Brakes OFF / ON) |
| **Alarms** | Operator | Active alarms, **What happened** (event log), **Localisation losses** with Show on map, Save report |
| **Maps** | Engineer | New map (survey), Continue mapping, saved revisions, **Edit areas**, Remove |
| **Routes** | Engineer | Route editor: steps, Measure, slow zones, Branch / POS stop points, Validate, Save, Create mission |
| **Monitor** | Engineer | Live diagnostics, topics, wheel and encoder detail |
| **I/O** | Engineer | Every DI / DO of the CK5162E, by name |
| **Params** | Engineer | Every value the running nodes use, beside the profile's |
| **Blind run** | Engineer | Commissioning moves without localisation |

### 8.2 Panel and keypad

| Key / button | Does |
|---|---|
| **START** / keypad **G** | MANUAL → AUTO; in AUTO starts / resumes the route; at a wait step = Continue |
| **STOP** / keypad **ENTER** | AUTO → MANUAL (aborts a run); in MANUAL = Reset (acknowledge a route FAULT) |
| **E-stop** | 0 V + brakes; run BLOCKED; release, then START to continue (no Reset needed) |
| Keypad **Q** | Switch MANUAL ↔ AUTO |
| Keypad **E** | Software E-stop (latched; ENTER releases it). Not a safety stop. |
| Keypad **W A S D** / arrows | Drive by hand, MANUAL only. Hold to move; let go to stop. |
| Keypad **F1–F4** | Go to POS 1–4 (AUTO, no run active, position confirmed) |

### 8.3 Start of shift

1. Check that the area is clear and the E-stop is released. Switch on. `amr.service` starts by itself.
2. Open the web page. Home shows Mode `IDLE`, Selector `MANUAL` and Drives `ARMED`. Don't touch the AMR for a few seconds while the IMU calibrates.
3. **If a start-up map is set,** Mode becomes `NAVIGATION` on that map by itself. Otherwise activate one: **Run → Map & pose → View / activate → Use this map on the vehicle**.
4. **Localise:**
   - **Set initial pose on map**: click the AMR's position and drag toward its heading. If it stands exactly on its mark, use **Initial pose = survey mark** or **= route start** instead.
   - Jog a little until **Can confirm** reads `YES` (scan match ≥ 0.6) and the red scan sits on the walls.
   - Press **Confirm: scans align**. Localisation becomes `READY`.
5. **START** once: the selector goes to AUTO, and the last mission used loads by itself (`READY`).

### 8.4 Make a map (Maps page)

1. Tape a start arrow on the floor. Park the AMR on it, facing the arrow.
2. Type the **Map id** and a description, then press **New map (start survey)**. Mode becomes `MAPPING`.
3. Drive the area **slowly** with the jog pad, or use **Brakes OFF (push)** and push it by hand.
   - Cover every aisle the routes will use, and a little beyond.
   - Loop back over mapped areas so SLAM can close the loop.
   - Avoid fast spins.
4. Return to the **same mark, same heading**, then press **Returned to start**. The closure should be a few cm and 1–2°.
5. Press **Save map revision**. The map is saved as `<id> rev N`. A revision never changes.

**Improve a map without driving it all again:**

| Tool | When |
|---|---|
| **Continue mapping** | Add a new area: start on the map's mark, drive the new area, come back, save → rev N+1 in the same coordinates |
| **Edit areas → Remove noise** | Lidar speckle in open floor |
| **Edit areas → Static obstacle** | A permanent thing the survey missed, or a no-go block |
| **Edit areas → Dynamic area** | Things that come and go (trolleys, pallets). Localisation ignores them; routes may pass (yellow). **Check it is clear before START.** |
| **Edit areas → Paint free / Erase to unknown** | An object that is gone for good / unsure |
| **Edit areas → Tolerance zone** | A spot that keeps losing its position although the map is right: inside it a correction is accepted with a poorer scan fit (45 %, up to 0.40 m / 8°). Keep it small |
| **Edit areas → Localisation quality** | Green / yellow / red per 0.5 m the AMR drives (scan fit, corrections, losses), with the weak spots worst first and a Tolerance zone / Mark dynamic button each. Also on the Routes page (tick **Localisation quality**) |
| **Rotate map** | Straighten the map along a long wall (Reference line) |
| **Re-map area** | A stretch really changed: Continue mapping through it, then draw **Re-map boxes**, **Preview**, **Save re-mapped revision** |
| **Changes seen during runs** | Red = mapped but gone, yellow = there but not mapped. Use **Mark dynamic** or **Re-map box** |

Every save makes a **new revision**. With **Bring routes and missions to the new revision** ticked (the default), the routes and missions are copied to it and checked again. A route that no longer fits is listed as **NOT brought**, with the reason. Then activate the new revision on the Run page.

### 8.5 Draw a route (Routes page; nothing moves)

1. Pick the map revision and type a **Route id**.
2. **Start pose (the homepost):** click and drag toward the heading. You can also use **Start = survey mark**, or **Start = AMR here** with the AMR localised on the spot. Mark the homepost on the floor.
3. Add steps:

   | Step | Notes |
   |---|---|
   | **Straight** | Click a point ahead |
   | **CCW / CW** 45 / 90 / 180 / 270 | Turn in place |
   | **Arc** | Radius ≥ 1 m |
   | **Reverse** | ≤ 2 m, blind, 0.30 m/s |
   | **Wait** | A named stop. The operator presses Continue or START to go on. |
   | **Go home** | Last step: end ≤ 5 m behind the start. The AMR closes the loop with a straight or an S-curve. |

4. Helpers:
   - **Measure** (distance, ΔX and ΔY in mm);
   - **×** deletes a step and **× to end** deletes it and every step after it;
   - **Undo**.
5. **Speed:**
   - each straight and arc has its own speed box (empty = the default);
   - **Speed waypoint** splits a straight;
   - **Slow zone on map**: on a loaded route, click A then B and type a speed. The part between runs slower. Use it for corners, doors and crossings.
6. **Validate.** Red steps hit a wall or unknown cells. Then **Save revision** and **Create mission from saved revision**.

**POS routes (4 stop points):**

1. Draw the **main route** once (e.g. `main`), from the homepost to **Go home**. Save it and create its mission.
2. For each POS:
   - Routes → **Branch**: pick **Main route** `main rev N`, then type the **Route id** (`pos1`…`pos4`) and the Wait name (`POS 1`).
   - Choose how it goes there and back:

     | Option | Movement |
     |---|---|
     | **sideways** (default) | S-curves, no rotation; the AMR keeps its heading |
     | **turn round, forward** | Turns 90°, drives to the point, comes back |
     | **reverse** | ≤ 2 m |

   - Press **Stop point on map** and click where the AMR must stop.
   - Then **Validate**, **Save revision**, **Create mission**.
   - **Sideways** needs the point at least **0.59 m** off the main straight (at R 1 m). It also needs room on the straight, about 1.9 m before the point and 1.6 m after it. The editor tells you what is missing.
3. **Main route changed?** Save it, then on each POS route press **Rebase on newest main**, Save, Create mission.

### 8.6 Run

1. AUTO (START once), with the mission `READY`.
2. Press **START**: a 2 s warning, then it drives. Or press **Go to POS n** / F1–F4, which loads the newest `posN` mission and starts it.

   | If you see | Do |
   |---|---|
   | `Start refused: … from the route start` | STOP, jog onto the start, then START twice |
   | `localisation not READY` | Set the initial pose and Confirm again |

3. **At the stop point** the run is `WAITING` (drives off, brakes held). Do the job, step clear, then press **Continue** or **START**. It checks the AMR is still within 0.20 m / 8° of the point.
4. **Holds** (run `BLOCKED`):

   | Cause | What happens |
   |---|---|
   | Lidar protective field | Resumes by itself once clear |
   | Path blocked | Retries by itself |
   | E-stop | Release it, then START |
   | Localisation lost | Relocalises itself (attempt n/3), then continues |

5. **STOP** aborts (back to MANUAL). **Pause** keeps the progress: **Prepare resume**, then START.
6. **After an Abort or FAULT:**
   - fix the cause and press **Ack fault**;
   - press **Continue route from here**, then START;
   - it continues from that step if the AMR is within 0.30 m / 20° of it.

   This works across restarts too.
7. `DONE`: the AMR stops on the homepost, slowly over the last 1.5 m.

**Cycle time** (Run → Mission):

- what is timed: HP → stop (holds are counted and shown), at the stop, and stop → HP;
- **Now** (live) and **Last cycle**;
- averages per POS over the newest 50 finished cycles, and the newest 20 cycles;
- **Download CSV**. Kept in `~/.amr/logs/cycle_times.jsonl`.

**Start-up map:** Run → Map & pose → pick the revision → **Make default at start-up**. **No default** goes back to starting in IDLE. After a reboot you still set the initial pose and Confirm.

### 8.7 End of shift

1. Finish or **Abort** the run.
2. Press **STOP** (MANUAL), then **Return to idle**. Park.
3. `sudo systemctl stop amr.service`, then switch off. The outputs drop to 0 V and the brakes are released so the AMR can be pushed.

---

## 9. Configuration

### 9.1 Vehicle profile: `profiles/amr-qr-01.json`

Every tunable value lives here. `AGV_PROFILE` selects the file. **Unknown or missing keys stop the service**, and `profile_name` must match the file name. `agv_core/config.py`'s docstrings and tuning notes are the reference for every key.

| Key | Now | Meaning |
|---|---|---|
| `vehicle.track_m` | 0.4289 | Effective wheel track (from the ground test) |
| `vehicle.wheel_dia_m` | 0.1811 | Wheel diameter |
| `vehicle.gear_ratio` / `motor_max_rpm` | 30 / 3000 | Top speed 0.94 m/s |
| `vehicle.invert_left` / `invert_right` | false / true | Motor direction |
| `qr_base.route_v_mps` | 0.70 | Route straight speed |
| `qr_base.arc_v_mps` | 0.40 | Arc and Go home speed |
| `qr_base.home_slow_m` / `home_slow_v_mps` | 1.5 / 0.25 | Slow approach into the homepost (0 = off) |
| `qr_base.ff_motor_rpm_per_volt` / `ff_offset_v` | 946.6 / 0.21 | Measured feedforward |
| `qr_base.kp_v_per_rad_s` / `ki_v_per_rad` / `i_max_v` | 0.05 / 0.3 / 0.3 | Speed trim PI |
| `qr_base.enc_invert_left` / `enc_invert_right` | false / true | Encoder sign |
| `qr_base.wheel_scale_left` / `right` | 1.0011 / 0.9988 | Per-wheel distance correction |
| `qr_base.imu_port` / `imu_baud` / `imu_gyro_sign` | /dev/amr_imu / 115200 / 1 | IMU |
| `qr_base.stall_s` | 2.0 | Wheel commanded but not turning → FAULT |
| `qr_base.keypad_name_contains` | "XING WEI" | Which USB keyboard is the keypad |
| `panel.destinations` | POS 1–4 → `pos1`…`pos4` | The Go-to-POS buttons |
| `timing.auto_start_delay_s` | 2.0 | Pre-move warning |
| `dio.ip` / `qr_base.ao_ip` | 192.168.1.40 / .30 | I/O modules |

After changing the profile, restart the service and check the Params page.

### 9.2 Service environment: `amr_ws/deploy/amr.env`

| Variable | Value | Meaning |
|---|---|---|
| `AGV_PROFILE` | `amr-qr-01` | Which profile |
| `AMR_MAPS_DIR` | `/home/amrslam/amr_maps` | Maps, routes, missions |
| `AMR_STATE_DIR` | `/home/amrslam/.amr` | Settings, logs, checkpoints |
| `AMR_LOC_BLANK_DYNAMIC` | `true` | AMCL ignores dynamic areas |
| `AMR_LOC_SMOOTH_POSE` | `true` | Corrections worked in smoothly while moving |

### 9.3 Other places

| File | What |
|---|---|
| `amr_bringup/launch/navigation_layer.launch.py` (`executor_overrides`) | AMR QR executor limits: `verify_position_m` 0.20, start gate, `auto_reloc_max` 3, home slow |
| `amr_localization/amr_localization/readiness.py` | Localisation jump limits (`jump_*`, tolerance zone `zone_*`) |
| `amr_bringup/launch/navigation_layer.launch.py` (`monitor_overrides`) | AMR QR localisation trigger `jump_dist_m` 0.20 |
| `amr_bringup/config/nanoscan3.amr-qr-01.yaml` | Scanner IP and port |
| `amr_bringup/config/scanner_fields.amr-qr-01.yaml` | Which output path is warning / protective |
| `amr_description/config/vehicle.amr-qr-01.yaml`, `footprint.amr-qr-01.yaml` | Lidar mount, body footprint |
| `~/.amr/web.json` | Engineer PIN |

---

## 10. Files, logs and data on the robot

| Path | Contents |
|---|---|
| `~/agv_can/` | This repository (git) |
| `~/amr_maps/<map>/rev<N>/` | Map revisions (image, yaml, pose graph, edits.json) |
| `~/amr_maps/<map>/routes/<route>/rev<N>.yaml` | Route revisions |
| `~/amr_maps/missions/` | Missions |
| `~/amr_maps/.trash/` | Removed maps, routes and missions. Move them back to undo. |
| `~/.amr/default_map.json` | Start-up map |
| `~/.amr/route_checkpoint.json` | Stopped route (for Continue route from here) |
| `~/.amr/loc_losses/` | Localisation-loss reports (newest 50) |
| `~/.amr/map_changes/` | Changes seen during runs, per revision |
| `~/.amr/loc_quality/` | Localisation quality along the routes, per revision |
| `~/.amr/logs/` | Event log, `cycle_times.jsonl`, `base.log`, `layer.log` |
| `~/.amr/runs/<stamp>/` | Recordings made with `tools/run_log.sh` |
| `journalctl -u amr.service` | Service log |

**Useful commands:**
```bash
systemctl status amr.service --no-pager
journalctl -u amr.service -f                              # live log
journalctl -u amr.service --since "10 min ago"
sudo systemctl restart amr.service
ros2 topic echo /drives/status --once
ros2 topic echo /amr/panel_state --once
ros2 topic echo /output_paths --field status              # scanner fields
ros2 service call /drives/ack_fault std_srvs/srv/Trigger  # clear a latched drive fault
tools/run_log.sh                                          # record one AUTO run for analysis
```

**Backup** maps and settings (do this before big changes):
```bash
tar czf ~/amr-backup-$(date +%Y%m%d).tgz -C ~ amr_maps .amr
```

---

## 11. Troubleshooting

| You see | Likely cause | Do |
|---|---|---|
| Drives not `ARMED` | E-stop, I/O module off, CAN down, push mode on | Alarms page; check 192.168.1.40 / .30, `ip link show can0`; **Brakes ON** |
| Selector `INVALID` / `STALE` | DIO module not answering | Check 192.168.1.40 and its cable |
| Drives `FAULT … stalled` | Wheel commanded but not turning for 2 s (blocked wheel, driver alarm, scanner OSSD cut, no motor power) | Fix it, then `ros2 service call /drives/ack_fault std_srvs/srv/Trigger` |
| Drives `FAULT … AGAINST the command` | A sign in the profile is wrong | **Do not drive.** Recheck on blocks (Part E) |
| `encoder feedback lost` / `I/O modules lost` | CAN or Modbus link dropped | Cables, `can0`, modules; then ack |
| Run `BLOCKED`, lidar stop with nothing there | Field set or dirty scanner window | Clean the window; check `/output_paths` and the field set |
| `LOC_JUMP` / Localisation `LOST` at the same place | Map no longer fits there (objects on mapped floor, few fixed walls) | Alarms → Localisation losses → **Show on map**. Red dots → **Dynamic area** or **Static obstacle**; add a **slow zone** through that spot; Re-map if it really changed; still faulting → **Tolerance zone** over it. Edit areas → Localisation quality shows every weak spot |
| `EXEC_ENDPOINT_MISSED` | Stopped > 0.20 m from a step end | Usually localisation at that spot; same as above |
| Offset at the homepost | Floor mark not under the drawn start, or poor localisation at HP | Alarms → `RUN_SUMMARY` (started / last stop); re-mark the floor or redraw the start |
| `turn centre drifted` | A wheel slipped or started late in a spin | Check the floor, load and wheels; Continue route |
| Mode `BASE_NOT_READY` / `LAYER_EXITED` | A process died | `~/.amr/logs/base.log` / `layer.log`; **Recover** or restart the service |
| Page shows an error / old layout after an update | The browser cached old scripts | **Ctrl+Shift+R** |
| `ModuleNotFoundError: agv_core` | `PYTHONPATH` not set | `source ~/agv_can/amr_ws/env/vehicle.sh` |
| `hardware launch refuses domain` | `ROS_DOMAIN_ID` isn't 10 | `source env/vehicle.sh` |
| `TypeError … device_id` | pymodbus < 3.10 | `pip install --break-system-packages "pymodbus>=3.10"` |
| `git pull` refuses: local changes | Files edited on the robot | Commit and push them, or `git stash` |
| Service won't start, profile error in journal | Bad or unknown key in the profile | Fix the key named in the message |

Every alarm code, its meaning and how it is cleared: [RUNBOOK.md §4](amr_ws/RUNBOOK.md).

---

## 12. Development

### 12.1 Repository layout

```
agv_core/            Vehicle library: profile loader (config.py), alarms, kinematics, drivers.
                     No ROS, no Flask; importable on any PC.
amr_ws/              ROS 2 workspace (colcon, --symlink-install)
  src/amr_base         qr_base_node (I/O, analog drives, encoders, IMU, keypad), cmd mux,
                       odometry, qr_calibrate / wasd_teleop bench tools
  src/amr_bringup      supervisor, launch files, mode FSM, start-up map, scanner config
  src/amr_localization localisation monitor, scan check, loss reports, pose smoother,
                       relocalisation, map-change tracking
  src/amr_mission      route executor, run FSM, survey moves, map bundles and edits
  src/amr_navigation   route model, compiler, validation, S-curve, footprint
  src/amr_maps         map storage
  src/amr_web          Flask web UI (templates, static JS/CSS), ROS adapter, cycle times
  src/amr_description  URDF and per-vehicle geometry
  src/amr_sim          fake base / panel / IMU / scan for tests
  src/amr_interfaces   messages and services
  deploy/              amr.service, amr.env, install.sh, validate.sh, udev + slcan (qr/)
  env/                 vehicle.sh / sim.sh shell environments
profiles/            One JSON per vehicle (amr-qr-01 = this AMR)
tests/               Offline checks of agv_core (run_all.py pins the check count)
tools/               run_log.sh, bag_report.py and other helpers
manuals/             Operator manual (PDF + source), plans, device notes
```

`agv_core` must never import ROS or Flask (`tests/test_layout.py` checks it).

### 12.2 Tests

```bash
cd ~/agv_can
python3 tests/run_all.py | tail -2                       # offline, pinned count (769)
cd amr_ws && source install/setup.bash && source env/vehicle.sh
env AMR_SIM_TESTS=0 ROS_DOMAIN_ID=89 python3 -m pytest -q src/*/test
ruff check agv_core tests && (cd amr_ws && ruff check src)
```
- When you add checks to `tests/`, raise `EXPECTED_CHECKS` in `tests/run_all.py` on purpose. Never lower it to get a green run.
- New web scripts share one global scope per page. `amr_web/test/test_page_scripts.py` catches duplicate top-level names.

### 12.3 Workflow

1. Edit on the development PC (or on the robot, see §7), on branch **`amr-slam`**.
2. Run the tests.
3. Commit and push to `origin amr-slam`.
4. Deploy on the robot (§7) and test on blocks or at low speed first.
5. Record behaviour changes in `amr_ws/OPERATE_AMR_QR.md`. Record alarm catalogue changes in `agv_core/alarms.py`, then regenerate the RUNBOOK block.

The operator manual PDF is built from `manuals/operator-manual/src/` (`build.py`, `content_en.py`, `content_id.py`, figures and screenshots).
