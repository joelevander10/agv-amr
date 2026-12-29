# AGV DC Supply

Controller for a magnetic-tape-following differential-drive AGV.
Python `asyncio` control loop plus a Flask web HMI in the same process.

Branch `agv-dc-supply` of the `agv-amr` repo.

## Hardware

| Part | Interface |
|---|---|
| Digital I/O module (buttons, brakes, direction, horn, pusher) | Modbus TCP |
| Analog output module (left / right motor speed, 0-5 V used) | Modbus TCP |
| Roboteq MGS1600 magnetic tape sensor | CAN (serial adapter, `CAN_PORT`) |
| RFID reader (UHF tags for speed / stop / pusher commands) | TCP |

IPs and ports are in the `networking` section of `parameters.json`.

## Install and run

```bash
git clone -b agv-dc-supply https://github.com/joelevander10/agv-amr.git
cd agv-amr
pip3 install pymodbus flask psutil numpy
python3 main.py
```

`numpy` is only needed for PID auto-tune. The web HMI is at `http://<agv-ip>:8000`.

Update an AGV that already has the repo: `git pull`, then restart the program.

## Web HMI

| Page | What it does |
|---|---|
| Home (`/`) | Mode, START / STOP AUTO, speed mode, manual jog, pusher, health |
| Log (`/log`) | Connections, sensor, analog output, DI/DO, event history, PID log |
| CAN (`/can`) | MGS1600 link status, frame rate and counters, CAN settings, live reading, raw flag bits |
| RFID (`/rfid`) | Reader link, counters, tag-to-command map, history of the last 60 tags (executed / unknown / ignored) |
| Params (`/params`) | Edit and save `parameters.json`, PID auto-tune panel |

## Modes

`standby`, `running` (AUTO), `manual`, `emergency`, `autotune`.
Speed modes: `EXTRA_SLOW`, `SLOW`, `NORMAL`, `HIGH`, `MAXIMUM`
(SLOW and NORMAL share one gain set).

## RFID commands

Tag to command map is `rfid_commands` in `parameters.json`.

| Tag | Command |
|---|---|
| 0100 / 0200 / 0300 | FAST / NORMAL / SLOW |
| 0500 / 0600 | MAXIMUM / EXTRA_SLOW |
| 0511 / 0611 | track left / right |
| 0400 | STOP (standby, PID reset) |
| 0030 | STOP then go |
| 0700 | HOME |
| 0800 / 0900 | pusher pin up / down |

## PID auto-tune

1. Put the AGV in STANDBY on a straight tape, with the area clear.
2. Params page, PID Auto-Tune panel: pick a speed mode, press START.
3. The AGV runs a relay (weaving) test, fits a model and suggests Calm,
   Recommended and Responsive gains.
4. Press APPLY on one. It takes effect immediately and is saved to
   `parameters.json` (a timestamped `.bak` is kept).

The test aborts on STOP, RESET, E-stop, joystick, DI8, lidar stop,
CAN timeout, tape lost or error limit.

Measure `SENSOR_LOOKAHEAD_M` (drive axle to MGS1600 sensor, in metres) on this AGV
and set it in the `autotune` section. The default 0.076 is a placeholder.

## Limits to know

- Motor voltage is clamped to **0-5 V** per motor in `modes.py`.
  `MAXIMUM` (1.15 m/s) asks for more than that, so the real top speed is lower.
- The voltage-to-rpm formula in `motion.py` (`rpm = 646.59 * V - 101.2`)
  should be checked against the real motor driver and measured speed.
- The HMI "Actual Speed" shows the commanded speed, not a measured one.

## Files

```
main.py            startup, Modbus clients, CSV PID log
modes.py           mode manager and AUTO PID loop
motion.py          speed / voltage maths and drive commands
autotune.py        PID auto-tune engine
io_hardware.py     DI/DO/AO/CAN readers and writers
rfid_processor.py  RFID tag handling
state.py           shared state and event history
config.py          loads parameters.json
parameters.json    all tunable parameters
app/               Flask HMI (app.py, templates, static)
```

## Safety

Keep the E-stop within reach when testing. Do not edit or restart the program
while the AGV is moving. Commit before changing gains or code on the AGV.
