# AGV KIM2A Controller

Controller software for the **KIM2A magnetic-tape AGVs**: tape following with PID control, RFID and magnetic-marker route
logic, 12 branch lines (CABANG), trolley stations through a Mitsubishi PLC, lidar safety, a USB keypad and a web HMI.

One code base runs both AGVs. Each AGV has its own **profile** (`profiles/<AGV_ID>.json`):

| AGV | Profile | Hardware |
|---|---|---|
| AGV1 KIM2A | `agv1_kim` | KIM2A, lidar on DI12–15 |
| AGV2 | `agv2_kim` | AGV Kayaba hardware, same route and stations as AGV1, no lidar yet |

![Main parts of the AGV](docs/images/agv_layout.png)

> More detail: the printable **[User Manual (PDF)](docs/AGV_KIM2A_User_Manual.pdf)** and the
> **[System Reference (PDF)](docs/AGV_KIM2A_System_Reference.pdf)**.

---

## Contents

1. [Features](#1-features)
2. [Hardware](#2-hardware)
3. [Repository layout](#3-repository-layout)
4. [Install from zero](#4-install-from-zero)
5. [Configuration (profiles)](#5-configuration-profiles)
6. [Commissioning checklist](#6-commissioning-checklist)
7. [Operation](#7-operation)
8. [USB keypad](#8-usb-keypad)
9. [Web HMI](#9-web-hmi)
10. [Route logic](#10-route-logic)
11. [Tuning](#11-tuning)
12. [PLC interface](#12-plc-interface)
13. [Logs and diagnostic tools](#13-logs-and-diagnostic-tools)
14. [Updating the software](#14-updating-the-software)
15. [Troubleshooting](#15-troubleshooting)
16. [Reference](#16-reference)

---

## 1. Features

- **Tape following:** PID on the MGS1600 tape position with a derivative filter, a gain set per speed mode, gain blending
  when the speed changes, speed reduction when off-centre, curve feedforward in SLOW and a steering limit.
- **Five AUTO speeds:** APPROACH, SLOW, MEDIUM, HIGH and MAX, each with its own gains and acceleration.
- **Route logic from the profile:** RFID tags and marker patterns trigger sequences (speed, track, stop, PLC request,
  homepost…). No code change is needed to change the route.
- **12 branch lines (CABANG)** chosen on the HOME page or with F1–F12. Lines are shown by name (SCB, Companion Flange, …).
- **Trolley stations:** proximity stop, ±15 mm in-position check, PLC sequence request, wait for complete, resume.
- **Lidar safety (AGV1):** outer field 60 % speed, middle field 30 %, inner field stop, ready check, area select.
- **Safety:** latched emergency stop, tape-loss stop, driver watchdogs, jog watchdogs, PLC emergency bits.
- **Operator interfaces:** panel buttons, USB keypad, web HMI (any browser), web button mode.
- **Tools:** PID auto-tune per speed, wheel-speed calibration, wheel balance, rotate 180° on the tape, run logs (CSV + plot)
  downloadable from the web page.

## 2. Hardware

![System architecture](docs/images/architecture.png)

| Part | Details |
|---|---|
| Drive | 2 BLDC wheels Ø 0.18 m, gearbox 1:30, track width 0.46 m. Speed by AO0/AO1 (0–5 V), direction and brake by DO |
| Tape sensor | Roboteq MGS1600, CAN 500 kbit/s, node 6, ~10 frames/s, via CANable2 USB (VID 16D0, PID 117E) |
| RFID | AGV1: **TZBOT TZS-RFID-T0030-B** (13.56 MHz, ISO15693 tags) on **RS485** through a USB-RS485 adapter, reading and writing (`rfid.TYPE` `"tzbot"`, `TZBOT_INTERFACE` `"rs485"`); CAN (500k, node 4) is still possible with `"can"`. Old reader / AGV2: Chafon CF821 UHF, TCP 192.168.5.10:2022 (`"chafon"`) |
| Digital I/O | Modbus TCP 192.168.1.31, 16 DI / 16 DO |
| Analog out | Modbus TCP 192.168.1.30, 2 channels (register base 4096) |
| PLC | Mitsubishi FX5U, SLMP 192.168.4.10:1280 (trolley conveyors and pushers) |
| PC | Ubuntu, Python 3.10+, web HMI on port 5000 (AGV1: 192.168.2.100) |
| Keypad | USB keypad "XING WEI" (evdev) |

### I/O map (AGV1)

Wiring diagrams (I/O and communication / CAN bus): User Manual 4.3 and 4.4, sources `docs/src/user_manual/fig/wiring_io.svg` and `wiring_comm.svg` (`python3 docs/src/user_manual/wiring.py`).

| DI | Signal | | DO | Signal |
|---|---|---|---|---|
| 0 | START button (rising edge) | | 0 / 1 / 2 | Left motor FWD / REV / BRAKE |
| 1 | RESET button (rising edge) | | 3 / 4 / 5 | Right motor FWD / REV / BRAKE |
| 2 | MAN/AUTO selector (ON = MANUAL) | | 8 / 9 | Lidar In1 / In2 (area select) |
| 3 | EMERGENCY (ON = emergency) | | 14 | LIGHT (on while RUNNING) |
| 8 | Station prox (rising edge = stop) | | 15 | HORN (on while RUNNING) |
| 12 | Lidar Out1 READY (ON = OK) | | | |
| 13 | Lidar Out4 OUTER (NC: OFF = object) | | **AO** | |
| 14 | Lidar Out3 MIDDLE (NC: OFF = object) | | 0 | Left wheel speed 0–5 V |
| 15 | Lidar Out2 INNER (NC: OFF = object) | | 1 | Right wheel speed 0–5 V |

AGV2 (Kayaba hardware) differs: inputs inverted (`DI_FLIPPED`), no START button (start with G or the web page), right motor
on DO4/5/6, horn on DO8, no light, no station prox yet, steering sign `ERROR_SIGN_FORWARD: 1`, network 192.168.2.20 / RFID
192.168.3.200. See `profiles/agv2_kim.json`.

## 3. Repository layout

```
main.py                 start-up: loads the profile, starts every driver, the mode manager and the web server
config.py               reads profiles/<AGV_ID>.json (+ saved PARAMS tuning) into constants, validates them
state.py                shared AGV state (sensor, I/O, mode, speed, sequence, lidar …)
modes.py                mode manager: ARMED / RUNNING / MANUAL / EMERGENCY, AUTO loop, horn, light, lidar
motion.py               wheel commands: rpm → AO voltage, direction and brake outputs
rotate.py               180° turn on the tape
autotune.py             relay PID auto-tune per speed mode
calibration.py          wheel-speed calibration runs
rfid_processor.py       passes RFID tags to the sequence engine
keyboard_control.py     USB keypad / web keyboard actions
safety_watchdog.py      driver link watchdog (DI, CAN, RFID) → SYSTEM ERROR
core/pid.py             PID controller
core/sequence_engine.py route logic: triggers, conditions, actions
core/track_select.py    left / right track selection at forks
drivers/                CAN MGS1600, CAN encoder, Modbus DI/DO/AO, RFID TCP, SLMP PLC, keypad (evdev)
app/app.py              Flask web HMI and API (port 5000)
app/templates/          HOME, MANUAL, IO, CAN, TROLLEY, PARAMS, ERRORS pages
profiles/               agv1_kim.json, agv2_kim.json — all settings and the route
debugging/              stand-alone test tools (section 13)
docs/                   manuals (PDF) and README images
data/                   saved PARAMS tuning (on the AGV only, not in git)
logs/                   controller logs and run logs (not in git)
```

## 4. Install from zero

On the AGV PC. The steps use the user `agv1-kim` and the folder `~/agv-kim2a-controller`; change them for another AGV.

### 4.1 Operating system and tools

1. Install **Ubuntu** (20.04 or newer) and create the user `agv1-kim`.
2. Install the basics:
   ```bash
   sudo apt update
   sudo apt install -y git python3 python3-pip python3-evdev
   ```
   Check `python3 --version` shows **3.10 or newer**.

### 4.2 Get the code

The code is on GitHub in the private repo **`joelevander10/agv-amr`**, branch **`agv-kim2a`**.

1. On github.com → Settings → Developer settings → **Fine-grained token**: repository `agv-amr` only,
   **Contents: Read-only**. Copy the token (`github_pat_…`).
2. Clone the branch (user name `joelevander10`, password = the token):
   ```bash
   git config --global credential.helper store
   git clone -b agv-kim2a https://github.com/joelevander10/agv-amr.git ~/agv-kim2a-controller
   ```
   No internet on the AGV? Clone on the laptop and copy the folder over, or push over SSH (section 14).

### 4.3 Python packages

```bash
cd ~/agv-kim2a-controller
pip install -r requirements.txt          # newer Ubuntu: add --break-system-packages, or use a venv
```

Packages: pymodbus ≥ 3.6, pymcprotocol, python-can, pyserial, Flask, matplotlib, numpy, evdev.

### 4.4 Permissions for the keypad and the CAN adapter

```bash
sudo usermod -aG input,dialout agv1-kim
sudo reboot
```

After the reboot check the keypad is found:

```bash
python3 debugging/list_keypads.py        # must list "XING WEI"
```

The CANable2 adapter is found automatically by its USB ID (slcan, 500 kbit/s); no `can0` set-up is needed.

### 4.5 Network

The PC must reach every device (table in section 2). Give the PC an address in each subnet (extra IPs on the Ethernet port,
or routing), and a **fixed** Wi-Fi address so the tablet always finds the HMI. Check every link:

```bash
python3 debugging/check_connections.py
```

### 4.6 First run by hand

```bash
AGV_ID=agv1_kim python3 main.py          # AGV2: AGV_ID=agv2_kim
```

Open `http://<AGV address>:5000` in a browser. Stop with Ctrl+C.

### 4.7 Start at boot (systemd)

Create `/etc/systemd/system/agv-controller.service`:

```ini
[Unit]
Description=AGV KIM2A controller
After=network-online.target

[Service]
User=agv1-kim
WorkingDirectory=/home/agv1-kim/agv-kim2a-controller
Environment=AGV_ID=agv1_kim
ExecStart=/usr/bin/python3 main.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now agv-controller.service
journalctl -u agv-controller.service -f       # live log
```

### 4.8 Allow the RESTART button on the web page

```bash
sudo visudo -f /etc/sudoers.d/agv-restart
```

and add:

```
agv1-kim ALL=(root) NOPASSWD: /usr/bin/systemctl restart agv-controller.service
```

### 4.9 MGS1600 sensor set-up (once, with the Roboteq tool)

- Centred over the tape at the front, **20–40 mm above the floor**.
- Tape width 25 mm setting for 30 mm tape: `^TWDT 0`.
- Polarity to match the tape: `TPOL 1` = North on top (default 0 = South on top). Markers use the opposite pole.
- Zero-calibrate away from steel (`%ZERO`), save (`%EESAV`). CAN node 6, 500 kbit/s.

## 5. Configuration (profiles)

All settings and the whole route are in **`profiles/<AGV_ID>.json`**. The controller reads it at start-up, so **restart
after every change**. `AGV_ID` chooses the file (default `agv1_kim`).

| Block | Contains |
|---|---|
| `networking` | IP addresses and ports |
| `io_mapping` | DI / DO channels, `DI_FLIPPED`, horn and light outputs and modes |
| `lidar` | Lidar inputs, area outputs, slow-down percentages (no block = lidar off) |
| `motor_channels`, `hardware`, `kinematics` | Motor outputs, motor map (rpm per volt), wheel, gearbox, sensor lookahead |
| `speeds` | AUTO / MANUAL speeds, accelerations, `HOMEPOST_START_SPEED` |
| `pid_tuning` | Gains per speed mode, clamps, `ERROR_SIGN_FORWARD` |
| `feedforward` | Curve feedforward (radius, direction, SLOW only) |
| `can_sensor`, `rfid` | Sensor and reader settings, floor-disturbance limits |
| `cabang_names` | Name of each branch line (12 lines) |
| `sequences` | The route logic (section 10) |
| `features`, `watchdog`, `keypad`, `rotate`, `encoder`, `calibration`, `slmp_plc` | Switches, timeouts, keypad, 180° turn, calibration, PLC map |

> **PARAMS values override the profile.** Values changed with APPLY on the PARAMS page (or an auto-tune) are saved on that
> AGV in `data/tuning_<AGV_ID>.json` and win over the profile after a restart. Copy them into the profile so git, the
> second AGV and a new installation get them too. **RESET TO PROFILE** on PARAMS deletes the saved file.

### Branch line names

```json
"cabang_names": {
  "point_1": "SCB",            "point_2": "Companion Flange", "point_3": "Hsg End",
  "point_4": "Shaft Yoke/Spline", "point_5": "Tube Yoke C", "point_6": "Flange Yoke A",
  "point_7": "Tube Yoke A",    "point_8": "Sleeve Yoke B", "point_9": "Sleeve Yoke A",
  "point_10": "Tube Yoke",     "point_11": "Flange Yoke B", "point_12": "Flange Yoke C"
}
```

## 6. Commissioning checklist

Do this after installing, and again for the parts you change.

1. **I/O** — on the IO page press each panel button and the emergency stop. Lidar READY (DI12) is ON; hold a box in front
   and the outer / middle / inner inputs switch.
2. **Sensor** — on the tape, HOME shows TAPE green and a position near 0 mm; slide the AGV sideways and the sign is right.
   Hold a marker strip left / right: the LEFT / RIGHT MARKER lamps light.
3. **MANUAL** — forward, reverse, spin, curve; releasing the key stops with brakes. Drive 5 m straight; if it pulls, set
   WHEEL BALANCE.
4. **Tags** — hold each tag under the antenna, note the number shown on HOME, replace the placeholder tags in the profile.
5. **Auto-tune** — PID auto-tune for SLOW, MEDIUM and HIGH on a clean straight.
6. **First AUTO at SLOW** (press 2 before START) with a person at the emergency stop: every speed tag, fork, station and
   the homepost.
7. **Stations** — each three times; the log shows `In position (… mm)`; the conveyor runs; the AGV drives on.
8. **Full speed** — laps empty and loaded, saving the run logs.
9. **Safety** — emergency stop and lidar inner field at HIGH: measure the stopping distance and set the lidar fields.
10. **AGV2 first run** — at SLOW it must steer *towards* the tape (else set `ERROR_SIGN_FORWARD` to -1) and take the first
    fork the right way.

> Run **one AGV at a time** on the route until traffic control between AGV1 and AGV2 is in place.

## 7. Operation

### 7.1 Modes

![Operating modes](docs/images/modes.png)

| Mode | Meaning |
|---|---|
| **ARMED** | AUTO selected, standing, ready for START. Always ARMED after power-on and after each AUTO trip. |
| **RUNNING** | Driving AUTO along the tape. Horn and light on. |
| **MANUAL** | Driven by the keypad or the MANUAL page. Brakes on when no key is held. |
| **EMERGENCY** | Emergency stop. Motors off, brakes ON (every stop brakes; switch the power off to push it). Latched until RESET. |
| **ROTATING** | 180° turn on the tape (T / Y), from MANUAL or ARMED. |
| **AUTO-TUNE / CALIBRATION** | Test runs started from PARAMS, from ARMED. |
| **SYSTEM ERROR** | A device stopped answering (DI module 1 s, CAN 1 s, RFID 5 s). Brakes until it is back. |

### 7.2 Controls

| Control | Use |
|---|---|
| MAN/AUTO selector (or keypad Q) | MANUAL or AUTO (ARMED). Q overrides until the selector is moved. |
| START (or keypad G) | Start AUTO from ARMED. Only when the tape is seen. |
| RESET (or ENTER) | End AUTO (back to ARMED), clear EMERGENCY, stop a test run. |
| EMERGENCY (or E, or web EMG) | Emergency stop from any mode. |
| Web button mode (MANUAL page) | On-screen START / RESET / MAN-AUTO / EMG instead of the panel. The physical E-stop always works. |

### 7.3 Daily start-up

1. Route clear; tape and tags undamaged and dry; wheels clean; battery charged.
2. Release the emergency stop, switch on. The controller starts by itself → **ARMED**.
3. Open the HMI on the tablet: `http://<AGV address>:5000`. Check: no EMERGENCY, no SYS ERROR, TAPE green, LIDAR CLEAR.
4. If needed drive the AGV to the homepost in MANUAL.
5. Test the emergency stop, then RESET.

### 7.4 Driving in MANUAL

1. Selector to MAN (or Q).
2. Hold **W / ↑** forward, **S / ↓** reverse, **A / D** spin, **W+A / W+D** curve — or hold the arrows on the MANUAL page.
3. A jog speeds up at `speeds.MANUAL_ACCEL_RATE` (0.5 m/s²: 0 → 0.5 m/s in 1 s). Release to stop: the AGV slows down
   at `speeds.MANUAL_DECEL_RATE` (0.5 m/s² = about 1 s / 25 cm from 0.5 m/s), then the brakes come on. Forward ↔
   reverse / spin first slows to 0, then starts again; curves keep their shape. `0` = at once (old behaviour);
   PARAMS > MANUAL SPEEDS > Start accel / Stop decel change them live. Emergency and a lidar block always stop at once. Speed 0.5 m/s straight, inner wheel 0.25 m/s in curves.
4. Selector back to AUTO (or Q) → ARMED.

### 7.5 Running AUTO

1. AGV ARMED on the tape at the homepost.
2. Choose the line: HOME → **Pilih Cabang** → line name → **SET**, or keypad **F1 … F12** (**0** clears).
   No line selected = the AGV stays on the main line.

   | Key | Line | Key | Line | Key | Line |
   |---|---|---|---|---|---|
   | F1 | SCB | F5 | Tube Yoke C | F9 | Sleeve Yoke A |
   | F2 | Companion Flange | F6 | Flange Yoke A | F10 | Tube Yoke |
   | F3 | Hsg End | F7 | Tube Yoke A | F11 | Flange Yoke B |
   | F4 | Shaft Yoke/Spline | F8 | Sleeve Yoke B | F12 | Flange Yoke C |

3. Press **START** (or G). The trip starts at HIGH; tags and markers do the rest (section 10).
4. At a trolley station the AGV stops, the PLC runs the conveyor, and the AGV drives on.
5. At the homepost (tag 0000 or the marker pair at SLOW) it brakes and returns to ARMED. Press START for the next trip.

> **Stopping:** RESET (or ENTER) ends AUTO → ARMED. After a stop in the middle of the route press **2 (SLOW)** before
> START — a new start is at HIGH.

### 7.6 Rotate 180°

From MANUAL or ARMED on straight tape: **T** (left) or **Y** (right). The AGV spins at 0.05 m/s, finds the tape after
~135°, creeps at 0.02 m/s and stops centred within 5 mm. T / Y again, STOP or RESET cancels; it gives up after 260° or 40 s.

### 7.7 Emergency stop and recovery

1. Emergency stop (button, E or web EMG) → EMERGENCY.
2. Remove the cause (brakes stay ON; to push the AGV, switch its power off first).
3. Release the button, press **RESET** → MANUAL or ARMED (by the selector).
4. In ARMED set the speed (2 = SLOW away from the homepost) and press START.

### 7.8 End of shift

Let the AGV finish its trip at the homepost → MANUAL → emergency stop → power off → charge. Report warnings from the ERRORS
page.

## 8. USB keypad

![Keypad map](docs/images/keypad.png)

| Key | Action | Type | Works in |
|---|---|---|---|
| W / ↑, S / ↓ | Forward / reverse | Hold | MANUAL |
| A / ←, D / → | Spin left / right | Hold | MANUAL |
| W+A, W+D, S+A, S+D | Curve forward / backward | Hold | MANUAL |
| G | START AUTO (tape must be seen) | Press | ARMED |
| 1 · 2 · 3 · 4 · 5 | APPROACH · SLOW · MEDIUM · HIGH · MAX | Press | ARMED, RUNNING |
| Q | MANUAL ↔ AUTO (until the selector moves) | Press | any |
| K / L | Follow left / right track | Press | ARMED, RUNNING |
| E | EMERGENCY STOP (latched until RESET) | Press | any |
| ENTER | RESET | Press | any |
| T / Y | Rotate 180° left / right (again = stop) | Press | MANUAL, ARMED |
| F1 … F12 | Select line 1 … 12 | Press | any |
| 0 | Clear the line selection | Press | any |
| Z / X | Pusher extend / retract (M2212 / M2213) | Hold | MANUAL, SLMP on |
| U / I / O | Top conveyor FWD / RVS / clear error | Hold | MANUAL, SLMP on |
| B / N / M | Bottom conveyor FWD / RVS / clear error | Hold | MANUAL, SLMP on |

Driving stops within 0.4 s when a key is released or the keypad is unplugged. PLC bits drop to 0 when the key is released
or the AGV leaves MANUAL; opposite keys held together cancel. Settings: profile block `keypad`.

## 9. Web HMI

Open `http://<AGV address>:5000`. The menu at the bottom switches pages.

**Operator and engineering mode.** Every browser starts in operator mode: the menu shows HOME, MANUAL and ERRORS only.
**ENGINEER** → 4-digit PIN (default **5555**) switches that browser to engineering mode with all pages; **EXIT ENG**, 30
minutes without using an engineering page, or a restart of the AGV software switches it back. The AGV checks it on every
request (engineering pages redirect to HOME with the PIN pad, engineering API calls get HTTP 403), each browser has its
own mode, and 5 wrong PINs lock the keypad of that device for 60 s. Set in the profile:
`"hmi": {"ENGINEER_PIN": "5555", "ENGINEER_TIMEOUT_S": 1800}`.

| Mode | Pages | Can do |
|---|---|---|
| Operator | HOME, MANUAL, ERRORS | Watch, choose the line, jog, web buttons, error log and run logs, RESTART |
| Engineering (PIN) | All | Also IO forcing, CAN/RFID monitors, write RFID tags, TROLLEY, PARAMS, auto-tune, calibration |

### HOME

![HOME while running](docs/images/hmi_home.png)

Mode lamps, tape position and markers, speed mode and commanded speed, PID output, wheel rpm and voltage, last RFID tag,
sensor rate, TRACK (left / right, FORK, SENSOR HOLD), **LIDAR** (CLEAR · OUTER · SLOW · MIDDLE · SLOW · INNER · STOP ·
NOT READY · STATION (IGNORED) · OFF), PLC bits and sequence engine status.

![HOME at the homepost](docs/images/hmi_home_armed.png)

In ARMED: **Pilih Cabang** (line by name) + **SET**; **CABANG AKTIF** shows the chosen line.

### MANUAL

![MANUAL page](docs/images/hmi_manual.png)

Hold-to-drive buttons (400 ms watchdog), ROTATE 180°, tape status, **WEB BUTTON MODE**.

### IO

![IO page](docs/images/hmi_io.png)

Every DI / DO live with its name.

### CAN

![CAN page](docs/images/hmi_can.png)

The CAN "black box" (`core/can_monitor.py`). Every frame **in (RX) and out (TX)** on the CANable bus, live; per id the
frame count, rate, age and longest gap; error counters (CAN error frames, send failures, short MGS1600 frames, link
losses, gaps longer than `can_monitor.GAP_S`). When the AGV **stops** — leaves RUNNING, EMERGENCY, SYSTEM ERROR, tape
lost or MGS1600 sensor failure while RUNNING, or the bus goes silent — the last `BUFFER_S` (10 s) of frames is saved to
`logs/can/` `POST_S` (2 s) later, so you can see whether CAN was healthy when it stopped. Open the files from the
SNAPSHOTS list, or press **SAVE SNAPSHOT NOW**. Settings: profile block `can_monitor`.

### RFID reader: TZBOT on RS485 (AGV1, default since 16 Dec 2026)

`rfid.TZBOT_INTERFACE` = `"rs485"` (`drivers/rfid_tzbot_serial.py`): one USB-RS485 adapter on the reader's
**yellow (A) / green (B) / blue (GND)** wires reads the tags and writes tag IDs. Pink / brown (CAN) stay
unconnected; if the reader was the last device on the CAN bus, keep a 120 Ω terminator at that end of the bus.

* **Reader settings** (TZBOT RFID Tool over the same adapter, connect at 9600, press **Load** first because
  **Save** writes every field shown): **RS485 Mode**, **38400**, Node ID **10** (= `TZBOT_RS485_ADDR`),
  **Broadcast**, cycle **10 ms**, **Save**, power the reader off and on.
* Broadcast frame (manual p.10), 16 bytes every cycle: `AA 53 29 01 NODE STATE STRENGTH D1..D8 AE`,
  ID = D1..D4 (the last tag; it stays when the tag is gone). A tag is under the reader only while STRENGTH > 0: the
  manual says STATE 0 = tag, but AGV1's reader sends STATE 0 with no tag too. AGV1's reader answers at 115200. `TZBOT_RS485_MODE` `"poll"` = Modbus RTU 04, registers 1000–1010,
  every `TZBOT_POLL_S` (reader in Poll mode).
* The baud is found by itself (`TZBOT_SERIAL_BAUD` first, then 9600 / 19200 / 38400 / 57600 / 115200); the RFID
  page shows port and baud. Port `TZBOT_SERIAL_PORT` `"auto"` = first USB serial port that is not the CANable.
  Ubuntu + CH340: `sudo apt remove brltty`, or `/dev/ttyUSB0` never appears.
* Stand-alone check (AGV software stopped): `python3 debugging/tzbot_rs485_test.py`.
* **`TZBOT_INTERFACE` `"auto"` (AGV1):** RS485 first. A failed RS485 try (no adapter, no frames at any baud, or no
  frame for 2 s) is retried; after `TZBOT_RS485_TRIES` (2) failed tries in a row the AGV reads the TZBOT's CAN frames
  (node 4) instead, and goes back to RS485 as soon as it works again (retried all the time). The RFID page shows the
  link in use. Switching takes ~1 s (adapter unplugged) to ~6 s (no frames); longer than the RFID watchdog (5 s)
  gives a SYSTEM ERROR that clears when the link is back. The reader sends tag data on **one** interface (RS485 Mode
  or CAN Mode), so CAN can only take over if the reader is in CAN Mode and on the CAN bus. Writing tags needs RS485.

### RFID reader: TZBOT on CAN (`TZBOT_INTERFACE` `"can"`)

`rfid.TYPE` = `"tzbot"`: the TZBOT TZS-RFID-T0030-B (`drivers/rfid_tzbot.py`) replaces the Chafon UHF reader.

* **Wiring:** red = +24 V, blue = 0 V, **brown = CAN_H, pink = CAN_L** onto the same CAN bus as the MGS1600
  (CANable). 120 ohm at both ends of the bus only.
* **Reader settings** (TZBOT RFID Tool, RS232/RS485 to a PC): interface **CAN**, CAN **500k**, CAN node **4**
  (= `rfid.TZBOT_NODE`), work mode **Broadcast**, cycle **10 ms**. Press *Save to reader*. Broadcast is required:
  its frames are also the reader's heartbeat (no frame for `watchdog.RFID_TIMEOUT_S` = SYSTEM ERROR).
* **Tags:** ISO15693 only (NXP ICODE SLIX). Write the AGV tag with the tool in *AGV tag (hex)* format, e.g. `00AC`;
  the AGV uses the low 16 bits of the tag ID, so the profile tag strings stay the same as with the Chafon.
* **CAN frames** (measured; the 8-byte layout in the manual is not what the reader sends), node 4:
  `0x184` [4] tag ID (big endian, the last one read - it stays when the tag is gone), `0x284` [1] strength
  (0 = no tag, about 0x18 with a tag), `0x384` [4] counter (+1 per new tag detection). The CAN page names them.
* **CANopen start:** the reader boots PRE-OPERATIONAL (heartbeat `0x704` = `7F`, no data). The controller sends an NMT
  start (`0x000: 01 04`) after connecting and again whenever that heartbeat is not `05` (OPERATIONAL).
* A tag counts only while its strength (`0x284`) is above 0; with no tag the reader keeps sending the last ID, which is
  ignored. While a tag stays under the reader it is queued at most every `TZBOT_EMIT_S` (50 ms).
* RFID page: reads = TZBOT frames with the tag (10 ms each), signal = strength /28. Stand-alone check (controller
  stopped, or from a laptop with a CANable): `python3 debugging/tzbot_can_test.py`.
* **Writing tags from the AGV** (RFID page, panel WRITE TAG): CAN cannot write, so the AGV writes over the reader's
  serial line with a USB-RS232 adapter on **white = reader TX → adapter RX, grey = reader RX ← adapter TX, blue = GND**
  (or USB-RS485 on yellow A / green B). The reader keeps reading on CAN at the same time. `rfid.TZBOT_SERIAL_PORT`
  `"auto"` = the first USB serial port that is not the CANable (or a fixed `/dev/serial/by-id/...` path),
  `TZBOT_SERIAL_BAUD` = the reader's RS232/RS485 baud, tried first; with no answer the AGV also tries 9600 / 19200 / 38400 / 57600 / 115200 (TZBOT default 9600, RS485 max 38400) and remembers the one that answered. On Ubuntu a CH340 adapter only appears as `/dev/ttyUSB0` after `sudo apt remove brltty`. Park the AGV with the floor tag under the reader
  (the panel shows its strength), type the AGV tag (hex, e.g. `00AC`, or decimal), press WRITE. Refused while the AGV
  is RUNNING / EMERGENCY / AUTOTUNE / ROTATING, and with no tag under the reader (unless confirmed). The reader shows
  the new ID only after the tag has left its field and come back: drive off and back over it in MANUAL to check.
* Back to the Chafon: `rfid.TYPE` `"chafon"`.

### RFID

![RFID page](docs/images/hmi_rfid.png)

The RFID "black box" (`core/rfid_monitor.py`). Live reads from the reader (tag, full EPC, RSSI, antenna, channel), and
one line per **tag pass** — the reads of one tag until it has not been read for `rfid_monitor.PASS_GAP_S` (1 s): how
many reads, how long it was under the reader, best / average RSSI, and the AGV mode, speed mode, target speed and
selected branch at that moment. A pass with `WEAK_READS` (1) read or fewer is **WEAK** (red): one more lost read and
the AGV would have missed the tag — slow down before it, raise the reader power, or bring tag and reader closer.
PER TAG shows, per tag, the passes, the fewest reads in one pass and whether a profile sequence uses the tag
(IN PROFILE NO = a tag nothing reacts to, e.g. a typo in the tag ID). Every pass is appended to
`logs/rfid/passes_YYYYMMDD.csv` (one file per day, `KEEP_DAYS` kept); a weak pass or a lost reader link also saves the
last `BUFFER_S` (60 s) to a snapshot `logs/rfid/rfid_*.txt`. Open the files from LOG FILES, or press
**SAVE SNAPSHOT NOW**; **CLEAR STATS** resets the page counters (files are kept). Settings: profile block `rfid_monitor`.

**Always reading:** with `rfid.INVENTORY` = `"continuous"` the controller itself starts a continuous
inventory on the reader right after connecting (`CF FF 00 01 05 00 00000000` = by time, no end), starts it again at
once when the reader ends it (status `12`), and again after `INVENTORY_REARM_S` (5 s) without any data (reader rebooted
or its settings were changed). So the reader reads all the time whatever work mode is saved in it (Answer or Active).
`"reader"` (default) = only listen (the reader must be saved in Active mode). On the CF821 in Active mode the
continuous inventory stopped all reads (2026-12-10), so it is off; power-cycle the reader if it was sent. The reader's RSSI is in 0.1 dBm;
the RFID page shows dBm.

### TROLLEY

![TROLLEY page](docs/images/hmi_trolley.png)

Conveyor and pusher buttons (MANUAL only), PLC X / Y lamps.

### PARAMS

![PARAMS page](docs/images/hmi_params_top.png)

Feature switches (CAN, RFID navigation, RFID sequence, SLMP, **LIDAR SAFETY** — until restart), live tuning, profile
values, wheel calibration and the PID auto-tune.

### ERRORS

![ERRORS page](docs/images/hmi_errors.png)

Warning / error log, **RESTART CONTROLLER** (not while RUNNING), **RUN LOGS**: SAVE CURRENT RUN and DOWNLOAD LATEST 5 (ZIP).

## 10. Route logic

The `sequences` list in the profile: each entry has a **trigger** (RFID tag, marker pattern, or tag then marker),
**conditions** (mode, speed, selected line) and **actions**.

### 10.1 Speeds

![What sets each speed](docs/images/speed_logic.png)

| Mode | Speed (m/s) | PID KP / TD / N |
|---|---|---|
| MAX | 1.0 (≈ 0.96 real at 5 V) | 1.15 / 0.30 / 20 |
| HIGH | 0.8 | 1.15 / 0.30 / 20 |
| MEDIUM | 0.5 | 1.15 / 0.30 / 20 |
| SLOW | 0.09 in the profile (0.18 set on AGV1's PARAMS) | 1.3 / 0.16 / 12 |
| APPROACH | 0.09 | 0.225 / 0.20 / 10 |

Acceleration 0.025 m/s² (separate for MEDIUM / HIGH / MAX), deceleration 0.15 m/s², approach 0.02 m/s², lidar 0.3 m/s².

### 10.2 RFID tags

| Tag | Action |
|---|---|
| `0014` | SLOW (no curve feedforward) |
| `001C` | MEDIUM **curve**: MEDIUM with the responsive MEDIUM CURVE gains until the next speed change (put `0015` after the curve). Marker rules with `requires_speed` MEDIUM (left → HIGH, right → SLOW) do **not** act in the curve (it counts as `MEDIUM_CURVE`). |
| `0015` | MEDIUM |
| `0016` | HIGH |
| `00AA` … `00B5` | Fork to line 1 … 12: SLOW + right track — **only for the selected line** |
| `00C1` … `00CB`, `00CE` | C-tag of line 1 … 12: selected line → MEDIUM + left track; any other line or none → HIGH |
| `00BA` | SLOW + right track (always) |
| `00BB` | Left track again after a merge |
| `00D1` / `00D2` | Straight zone start / end: drive straight without the sensor over a floor disturbance (max 3 m) |
| `000C` | Checkpoint: brake, hold 4 s, continue |
| `00CC` / `0078` / `00CD` | Trolley station 0 / 1 / 2 |
| `0000` | Homepost: brake, AUTO ends (ignored for 5 s after START) |

Line 12 uses `00CE` because `00CC` is the station tag. Fork, C-tag, `00BB` and `00D1/00D2` numbers are **placeholders**:
replace them with the scanned tags. Every tag pass is logged as `RFID 0015 passed: N reads in T s`; "only 1 read" means the
tag was nearly missed.

### 10.3 Markers

![Tape and marker placement](docs/images/tape_markers.png)

| Marker pattern | Only at | Result |
|---|---|---|
| Left + right together | HIGH | MEDIUM |
| Left only, held 0.5 s | MEDIUM | HIGH |
| Right only, held 0.5 s | MEDIUM | SLOW |
| Left + right together, held 0.5 s | SLOW | Homepost: AUTO ends |

A trip that starts on the homepost pair ignores it until the AGV has driven off it, so it starts at HIGH
(`HOMEPOST_START_SPEED`).

### 10.4 Branch lines (CABANG)

![Branch selection](docs/images/branches.png)

### 10.5 Trolley stations

![Station sequence](docs/images/station.png)

| Station | Tag | Approach | PLC sequence |
|---|---|---|---|
| Trolley load 0 | `00CC` | APPROACH, prox within 45 s, wait 1 s | SEQ 0 (M2010 / M2040) |
| Trolley load 1 | `0078` | APPROACH, prox within 30 s, wait 1 s | SEQ 1 (M2011 / M2041) |
| Trolley load 2 | `00CD` | SLOW, prox within 30 s | SEQ 2 (M2012 / M2042) |

### 10.6 Lidar (AGV1)

![Lidar fields](docs/images/lidar.png)

| Output | DI | Action | At HIGH 0.8 m/s |
|---|---|---|---|
| Out4 outer | 13 | 60 % of the current speed | 0.48 m/s |
| Out3 middle | 14 | 30 % of the current speed | 0.24 m/s |
| Out2 inner | 15 | Stop; drive on 2 s after clear | 0 |
| Out1 ready | 12 | OFF = lidar fault → stop | 0 |

Only while AUTO drives forward. The field **distances** are set in the lidar's own software. In1 / In2 (DO8 / DO9) select
one of four field sets with the action `{"type": "set_lidar_area", "area": [true, false]}`; default both OFF. The fields
are ignored while a trolley station is armed or docking (`IGNORE_AT_STATIONS`) — the ready check is not.

### 10.7 Laying the route

![Tape layout rules](docs/images/tape_rules.png)

- Flexible ferrite tape, **North pole up**, 30–50 mm wide (KIM2A: 30 mm). Markers: opposite pole, 15–30 mm beside the tape.
- Curve radius **≥ 1000 mm**; branch / merge **20°** (max 30°), radius 600 mm; joints flush, gaps ≤ 10 mm.
- SLOW tag (0014) before every curve, MEDIUM tag (0015) on the straight after it. Curve feedforward assumes a 3.5 m radius;
  for a tighter curve give its tag `"radius_m"` and `"corner": "left"/"right"`, or `"corner": false`.
- RFID: on-metal tags near steel, keep them dry, double tags (same ID 20–30 cm apart) at speed changes, forks and the
  homepost. Marker strips ≥ 0.4 m long for a 0.5 s hold at MEDIUM; homepost pair ≥ 0.15 m.

## 11. Tuning

- **Live tuning** — PARAMS → LIVE TUNING → APPLY. Works at once, saved in `data/tuning_<AGV_ID>.json` (section 5). Locked
  while RUNNING, in EMERGENCY and during the auto-tune.
- **Wheel balance** — if the AGV pulls when driving straight: positive for a pull to the RIGHT, negative for a pull to the
  LEFT, in 1–2 % steps. Works in MANUAL and AUTO.
- **PID auto-tune** — ARMED on a long clean straight → PARAMS → PID AUTO-TUNE → speed mode → START. The AGV weaves gently for up
  to 10 s and proposes **Calm / Recommended / Responsive** gains; APPLY one and check with a normal run.

![Auto-tune](docs/images/hmi_autotune.png)

## 11b. Fleet manager (VDA 5050)

The AGV can be driven by a fleet manager (master control) over **VDA 5050 2.0.0** (`core/vda5050.py`, profile block
`vda5050`). Messages are JSON over MQTT, topics `uagv/v2/IGP/KIM2A-1/<topic>`:

| Topic | Direction | What |
|---|---|---|
| `order` | fleet → AGV | Route as nodes (= RFID tags) and edges (= tape). The line (like HOME): the first node that names one (`NODE_TARGETS` such as branch wait tag `00E1` → CABANG 1, `point_1`, a line name); else a main-line wait tag `01E1` … (`"main"`) = main loop; else the first fork / C-tag (`00AA`/`00C1` …). An order update keeps the line; the operator then presses **START on the AGV** (`START_ON_ORDER` false; HOME shows PRESS START). Finished at the homepost. |
| `instantActions` | fleet → AGV | `startPause` (hold on the spot, brakes on, stays RUNNING), `stopPause`, `cancelOrder` (end AUTO → ARMED), `stateRequest`, `factsheetRequest` |
| `state` | AGV → fleet | Every change and every `STATE_PERIOD_S`: order, last tag (`lastNodeId`), nodes still to go, driving, paused, errors, E-stop, mode |
| `connection` | AGV → fleet | ONLINE / OFFLINE / CONNECTIONBROKEN (MQTT last will), retained |
| `factsheet` | AGV → fleet | Tape AGV (PHYSICAL_LINE_GUIDED, RFID), speeds, supported actions, retained |

Safety: orders are refused in MANUAL, EMERGENCY and SYSTEM ERROR and while AUTO already runs without an order; nothing
from the fleet can clear an emergency (cancelOrder is not a RESET). A RESET on the AGV ends a fleet pause; RESET while
an order runs ends the order. Node / edge actions (pick, drop …) are not supported yet and are reported FAILED. HOME
shows **FLEET: ONLINE · ORDER … → line · PRESS START / PAUSED / WAIT FOR RELEASE** next to CABANG AKTIF.

**Setup (broker on the AGV PC):**
```bash
sudo apt install mosquitto
pip install paho-mqtt
# let other PCs (the fleet manager) connect - LAN only, no password:
printf 'listener 1883 0.0.0.0\nallow_anonymous true\n' | sudo tee /etc/mosquitto/conf.d/agv.conf
sudo systemctl restart mosquitto
```
Profile: `"vda5050": {"ENABLED": true, "BROKER_HOST": "127.0.0.1", "SERIAL_NUMBER": "KIM2A-1", …}`. With a central
broker for several AGVs, set `BROKER_HOST` to its IP and give every AGV its own `SERIAL_NUMBER`.

**Test fleet page** (any PC with Python, or the AGV itself):
```bash
pip install paho-mqtt flask
python3 tools/vda5050_fleet_test.py --broker <AGV IP>      # open http://localhost:8090
```
It lists every AGV on the broker with its state; choose a line or the main loop → **SEND ORDER**,
**PAUSE / RESUME / CANCEL ORDER**, and runs the traffic manager below (`--merges`, `--virtual`, `--routes`: see
`--help`).

### Traffic control (two or more AGVs on one route)

The fleet manager decides who goes first; the AGV only obeys **released** nodes. An order's nodes up to the last
released one are the *base*, the rest the *horizon* (`released: false`). The AGV:

* reads its **last released node** while later nodes are not released → slows down with `DECEL_RATE`, holds with
  the brakes on, still RUNNING. State: `driving` false, `newBaseRequest` true, info `waitingForRelease`. HOME:
  **WAIT FOR RELEASE at 01E1** (amber).
* gets an **order update** (same `orderId`, `orderUpdateId` + 1, starting at that last released node) releasing more →
  drives on by itself, no START. If the update comes before it gets there, it does not stop at all.
* reads a node that is **not released** (wait tag missed) → hard stop at once, error `nodeNotReleased`, red on HOME;
  it drives on when the fleet releases that part.
* keeps waiting if the broker is lost. RESET / cancelOrder end AUTO as usual; PAUSE still works.
* An order with every node released behaves exactly as before.

**Tags at each merge** (merge k = where CABANG k joins the main line again; IDs are free on the route):

| Tag | Where | k = 1 … 12 |
|---|---|---|
| Branch wait | in branch k, before the merge | `00E1` … `00E9`, `00EA`, `00EB`, `00EC` |
| Main-line wait | on the main line, before merge k | `01E1` … `01EC` |
| Exit | on the main line after the merge, both AGVs fully clear | `00F1` … `00FC` |

![Traffic tags at a merge](docs/images/traffic_merge.png)

* Put a **SLOW tag `0014` before every wait tag**: at SLOW the AGV stops within ~0.1 m of the tag (MEDIUM 0.5 m/s
  needs ~0.85 m at 0.15 m/s²). The stop must end before the **clearance point** (where the branch is AGV width +
  0.3 m from the main line).
* Lay wait tags as **double tags** (same ID 20–30 cm apart): one missed read is then harmless.
* Every node in an order needs a **unique ID**. Tags that repeat (`0014`, `0015`, `00BB` …) do their speed / track
  job but are never nodes. Do not use fork / C-tags of other lines as nodes in a main-loop order — the line is taken
  from the wait tags (`NODE_TARGETS` in the profile: `00Ek` → `point_k`, `01Ek` → `"main"`).
* Both AGVs must use the **same broker** (AGV2 profile: `vda5050.BROKER_HOST` = the broker PC, `ENABLED` true,
  `SERIAL_NUMBER` KIM2A-2).

**Test fleet traffic manager** (`tools/fleet_traffic.py`): one AGV per merge zone. An order is sent released up to
its first wait tag; an AGV that is RUNNING and has passed the node before that wait tag asks for the zone; a free zone
goes to the asker chosen by the **priority rule** (**main line first** = default / first come first served / branch first / AGV
priority number); the AGV gets the zone by an order update up to its next wait tag; the zone is free again when it
reports the exit tag. An AGV asks for its next zone only after leaving the previous one, so there is no deadlock.

```bash
python3 tools/vda5050_fleet_test.py --broker <broker IP> --merges 1            # merge 1 has its tags laid
python3 tools/vda5050_fleet_test.py --broker <broker IP> --merges 1 --virtual 1   # + a virtual AGV to test with one real AGV
```
Default routes assume each branch joins the main line right after itself (fork k, branch k, merge k, fork k+1 …):
main loop `0000 → 01E1 → 00F1 → … → 0000`, line k `… → 00Ek → 00Fk → …`. Other layouts: `--routes routes.json`
(`{"point_1": ["0000", "00E1", "00F1", "0000"], "main": [...]}`). The virtual AGV
(`tools/vda5050_virtual_agv.py`) runs the real AGV's VDA 5050 code and reads one tag every 3 s.

## 12. PLC interface

Mitsubishi FX5U, SLMP every 20 ms. R = AGV reads, R/W = AGV writes.

| Device | Meaning | Dir |
|---|---|---|
| M0 … M4 | PB START AUTO · MODE MAN · MODE AUTO · EMERGENCY · MASTER ON | R |
| M2000 | AGV READY | R/W |
| M2001 / M2002 | AGV EMERGENCY / request trolley emergency | R/W |
| M2003 / M2004 / M2005 | AGV MANUAL / AUTO / RUNNING | R/W |
| M2010 … M2018 | Request sequence 0 … 8 (1 s pulse) | R/W |
| M2040 … M2048 | Sequence 0 … 8 complete | R |
| M2212 / M2213 | Pusher extend / retract (MANUAL) | R/W |
| M2104 / M2105 / M2106 | Top conveyor FWD / RVS / clear error (MANUAL) | R/W |
| M2124 / M2125 / M2126 | Bottom conveyor FWD / RVS / clear error (MANUAL) | R/W |
| Y0–Y7, X0–X13 | Conveyor outputs and trolley inputs | R |

A sequence is requested only from a station sequence (tag + prox + in-position check). Every conveyor start is logged
with who requested it. Both AGVs use the same request bits: only one AGV at a station at a time.

## 13. Logs and diagnostic tools

- **Controller log:** `journalctl -u agv-controller.service -f`, or the ERRORS page.
- **Run logs:** every AUTO trip (tape error, rpm, voltage, PID terms, speed, tracks, tags, events) as CSV + plot.
  ERRORS → RUN LOGS → DOWNLOAD LATEST 5 (ZIP). Send these when reporting a driving problem.
- **Cycle time homepost → homepost:** HOME → CYCLE TIME shows the running trip (NOW), LAST, TODAY, AVERAGE / best /
  worst and the last 10 cycles; every cycle is appended to `logs/cycle_times.csv` (date, start, end, seconds, line,
  interrupted). Start = START at the homepost, end = AUTO ends at the homepost; stops on the way are included. AUTO
  stopped on the way and started again = same cycle, marked interrupted (*), left out of average / best / worst.

Stand-alone tools (stop the service first: `sudo systemctl stop agv-controller.service`):

| Tool | Use |
|---|---|
| `debugging/check_connections.py` | Check every device link (CAN, Modbus, RFID, PLC) |
| `debugging/debug.py` | Live terminal monitor of all hardware |
| `debugging/list_keypads.py` | Show the keypads Linux sees |
| `debugging/read_dio.py`, `write_do.py` | Read the inputs / set an output |
| `debugging/motor_test.py`, `analog_output.py` | Drive a motor / set an AO voltage for wiring checks |
| `debugging/can_reader.py` | Raw MGS1600 CAN frames |
| `debugging/rfid_reader.py` | Raw RFID reads |
| `debugging/slmp_tester10.py` | PLC link test |
| `debugging/verify_wheel_speed.py` | Real wheel speed vs. command |
| `debugging/read_can_encoder.py`, `read_encoder_info.py` | Calibration encoder |

## 14. Updating the software

![Update flow](docs/images/update_flow.png)

1. **Laptop:** edit, then in GitHub Desktop **Commit to agv-kim2a** → **Push origin** (repo `agv-amr`, branch `agv-kim2a`).
2. **AGV (SSH):**
   ```bash
   cd ~/agv-kim2a-controller
   git pull
   sudo systemctl restart agv-controller.service     # or RESTART CONTROLLER on the ERRORS page
   ```
3. **No internet on the AGV:** from the laptop push straight to the AGV over the AGV network:
   ```bash
   git remote add agv agv1-kim@<AGV address>:/home/agv1-kim/agv-kim2a-controller   # once
   git push agv agv-kim2a
   ```
   Once on the AGV, allow a push to update its checked-out files:
   `git -C ~/agv-kim2a-controller config receive.denyCurrentBranch updateInstead`
4. Reload the web page and do a short AUTO test at SLOW.

Do not edit code or the profile while the AGV is RUNNING.

## 15. Troubleshooting

| Symptom | Check / remedy |
|---|---|
| START does nothing | Must be ARMED (selector AUTO) with TAPE green; in EMERGENCY press RESET first |
| LIDAR NOT READY, AGV won't drive | Lidar off or DI12 wiring. PARAMS → LIDAR SAFETY off only for testing |
| AGV stops and drives on by itself | Lidar inner field; drives on 2 s after it clears |
| LOST TAPE / CAN TIMEOUT | Off the tape, damaged tape, or CAN adapter / sensor link. Check SENSOR Hz on HOME |
| SYS ERROR | DI module, CAN or RFID stopped answering: cables, power, addresses |
| Drifts and leaves the tape at HIGH | Missed SLOW tag before a curve, still on the right track, or wheel imbalance. Save the run log |
| Tag missed ("only 1 read") | Slow down before it, double the tag, antenna height / power, dry tag, on-metal tag |
| Fork ignored | Wrong or no line selected; placeholder tag not replaced |
| Station: no stop | Prox target or DI8. After the timeout the AGV drives on |
| NOT IN POSITION, conveyor not started | AGV not within ±15 mm; check the tape at the station, then RESET |
| MANUAL drifts | Wheel balance (section 11) |
| Keypad does nothing | MANUAL needed for driving; `list_keypads.py`; user in group `input` |
| TROLLEY keys do nothing | MANUAL only, SLMP on, PLC reachable |
| RESTART button: sudo not configured | Add the sudoers rule (4.8) |
| `git pull`: Could not resolve host | No internet: use `git push agv` (section 14) |
| SSH: host identification has changed | `ssh-keygen -R <address>`, check the fingerprint |

## 16. Reference

### Sequence actions

| Action | Effect |
|---|---|
| `set_speed` | Speed mode; optional `corner` (`left` / `right` / `false`) and `radius_m` |
| `set_track` | Follow the left or right track |
| `sequence_stop` / `stop_agv` / `wait_seconds` | Brake and hold / brake / wait |
| `wait_marker` | Wait for a marker or the prox input (with timeout) |
| `wait_in_position` | Check the lateral position before a PLC request |
| `plc_request` / `wait_plc_complete` | Pulse a sequence request / wait for complete |
| `resume` | Drive on at a speed |
| `sensor_hold`, `straight_start`, `straight_end` | Ignore the sensor over a floor disturbance |
| `end_run` | Homepost: end AUTO |
| `set_lidar_area` | Choose the lidar field set (In1, In2) |

Trigger fields: `type` (`rfid`, `marker`, `rfid_then_marker`), `rfid_tag`, `marker_side` (`left`, `right`, `both`,
`left_only`, `right_only`, `prox`), `hold_s`, `requires_target` / `unless_target` (line), plus `requires_speed`,
`requires_mode`, `cooldown_s` on the sequence.

### Web API

| Endpoint | Purpose |
|---|---|
| `GET /api/state` | Full AGV state |
| `POST /api/hmi/login` `{"pin": "5555"}`, `POST /api/hmi/logout`, `GET /api/hmi/role` | Engineering mode on / off / which mode. Operator mode may call only state, fork_target, wifi, manual/command, rotate, keyboard, web_button, errors, runlogs and restart; every other call needs engineering mode (HTTP 403) |
| `POST /api/manual/command` | Jog (MANUAL, 400 ms watchdog) |
| `POST /api/keyboard`, `POST /api/rotate` | Keypad actions, 180° turn |
| `POST /api/fork_target` | Set or clear the line |
| `/api/params`, `/api/params/features`, `/api/params/tuning` | Settings, switches, live tuning |
| `/api/autotune`, `/api/calibration` | Auto-tune, wheel calibration |
| `/api/trolley/state`, `/api/trolley/write` | PLC trolley bits |
| `GET /api/io`, `/api/errors`, `/api/runlogs` | I/O, error log, run logs |
| `GET /api/can`, `POST /api/can/snapshot`, `GET /api/can/snapshot/<file>` | CAN monitor, save a snapshot, read one |
| `GET /api/rfid`, `POST /api/rfid/snapshot`, `POST /api/rfid/clear`, `GET /api/rfid/file/<file>` | RFID monitor, save a snapshot, clear the stats, read a snapshot or pass CSV |
| `GET /api/rfid/tzbot`, `POST /api/rfid/tzbot/write` `{"id": 172}` | TZBOT: tag under the reader, serial port; write a tag ID |
| `POST /api/restart` | Restart the controller service |

### Glossary

| Term | Meaning |
|---|---|
| CABANG | Branch line of the route (SCB, Companion Flange, …) |
| Homepost | Parking point where each AUTO trip ends |
| Track (left / right) | At a fork the sensor sees two tapes; the AGV follows the chosen one |
| Marker | Short opposite-pole tape strip beside the guide tape |
| C-tag | Line tag 00C1 … 00CB, 00CE |
| Profile | JSON settings file of one AGV |
| SLMP | Mitsubishi MC protocol over Ethernet |
