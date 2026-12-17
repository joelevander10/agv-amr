# IO mapping: motor drivers, safety circuit (no safety PLC), digital IO module

> **No safety PLC (2026-12-17, AGV Goodyear).** The SICK Flexi Soft (FX3-CPU0, FX3-XTIO, FX3-MOC0)
> and the two DFS60S safety encoders are removed. The E-stop and the nanoScan3 OSSD pair now drive
> the HWTO inputs directly (section 2). The schematic sheets (`proj01-sheet-*.html`, `../01-schematic-iec/`)
> still show the PLC and are **superseded by this file** until they are redrawn.

Source: `proj01-sheet-00..10.html`, updated 2026-11-15 to the owner-confirmed hardware and the IEC set (`../01-schematic-iec/`, circuit diagram IGP-IPR-CD-001). The IEC tag of each device is given in brackets after its JIS name, as on the sheets; the full list is `../01-schematic-iec/designation-map.md`. PNG, PDF and anything in the root codebase can be stale and were not used.
Terminal-block numbers are left out on purpose. This is just what goes where.

Net names used below: `1P24` / `1N24` = 24 V / 0 V after MCB-04 (1-pole: only + is switched). `1N48` = 48 V return.
Driver 01 = LEFT motor, Driver 02 = RIGHT motor.

---

## 1. Motor drivers (2 × BLVD-KRD, Oriental Motor): DRIVER 01 (-TA1), DRIVER 02 (-TA2)

Sheets 02, 04, 06, 07.

### Power (driver power connector, cable LC03D06A)

| Driver | 48 V + | 48 V − | Earth |
|---|---|---|---|
| Driver 01 (-TA1, left) | 2P48 (battery -GB1 → MCB-01 (-QA1) → MCB-02 (-FC1), ABB S201-C13, 1P 13 A) | 1N48 | PE |
| Driver 02 (-TA2, right) | 3P48 (battery -GB1 → MCB-01 (-QA1) → MCB-03 (-FC2), ABB S201-C13, 1P 13 A) | 1N48 | PE |

- All motor and brake power comes in on the LC03D06A cables, through the driver.
- Motors (-MA1 left, -MA2 right): BLMR6400SKM-GFV-B with gearhead GFS6G30FR (1:30).
- The motor itself (UVW and encoder) connects with the Oriental Motor cable CCM020B1AAF (2 m). The 28-pin connector below is for control only.

### 28-pin control connector: wired pins

Same on both drivers. Only the pins below are connected.

| Pin | Signal | Goes to | What it is |
|---|---|---|---|
| 5 | CAN_L | CAN L bus (sheet 06) | Drive command and feedback from the IPC |
| 6 | CAN_H | CAN H bus (sheet 06) | same |
| 7 | CAN_GND | CAN GND bus (sheet 06) | same |
| 20 | NET-VIN | 1P24 | 24 V supply for the driver's control and network side. Wire marker at the driver: 1P24 |
| 21 | NET-GND | 1N24 | its 0 V. Wire marker at the driver: 1N24 |
| 11 | HWTO1+ | E-stop NC pole 1, fed by nanoScan3 **OSSD1.A** (section 2) | Hardwired torque-off channel 1 |
| 12 | HWTO1− | 1N24 | HWTO1 return |
| 26 | HWTO2+ | E-stop NC pole 2, fed by nanoScan3 **OSSD1.B** (section 2) | Hardwired torque-off channel 2 |
| 27 | HWTO2− | 1N24 | HWTO2 return |
| 14 | EDM− | not connected (no safety PLC to read it) | — |
| 28 | EDM+ | not connected | — |

- Each HWTO channel feeds both drivers in parallel. Driver 02's HWTO+ is jumpered on the terminal block from Driver 01's.
- The factory jumpers 11–25, 12–26 and 13–27 are **removed** on both drivers.
- Not connected: pins 1–4 (OUT0/OUT1), 8–10 and 22–24 (485 / TR), 13 (0V), 15–19 (IN-COM, IN0–IN3), 25 (+V). The drivers take no commands on their own digital inputs. Motion comes only over CAN.
- All safety wiring is AWG22 orange.

### CAN bus (sheet 06)

- The USB-CAN interface (-TF1) is a **CANable V2.0S** on the **IPC USB port** (-KE3, NEXCOM NEU-X102-N97). It feeds a single CAN H / L / GND bus, 125 kbit/s, CANopen.
- The 120 Ω termination is **built into the CANable V2.0S**. There is no separate terminating resistor at that end.
- On the bus: Driver 01 (node 1), Driver 02 (node 2), the **MLSE line sensor** (-BG3, node 10) and the **battery BMS** (-GB1).
- The line sensor **SICK MLSE-0200A2NQ0** has **no internal terminator**, so the far bus end is open «confirm».
- Line sensor cable: SICK YF2A14-020UB3XLEAX (M12 4-pin female → open end). It carries power and CAN:

| M12 pin | Core | Signal | Goes to |
|---|---|---|---|
| 1 | brown | L+ | 1P24 (sheet 04) |
| 2 | white | CAN-H | CAN H bus (sheet 06) |
| 3 | blue | GND | 1N24 (sheet 04) |
| 4 | black | CAN-L | CAN L bus (sheet 06) |

---

## 2. Safety circuit without a safety PLC (sheets 03, 07, 08, 10 superseded)

The stop is wired directly, with no controller in between:

```
nanoScan3 OSSD1.A ──► E-stop NC pole 1 ──► HWTO1+ Driver 01 ──┬─► HWTO1+ Driver 02
nanoScan3 OSSD1.B ──► E-stop NC pole 2 ──► HWTO2+ Driver 01 ──┬─► HWTO2+ Driver 02
1P24 ──────────────► E-stop NC pole 3 ──► DIO DI09 (E-stop signal to the PC, HIGH = released)
HWTO1− / HWTO2− of both drivers ──► 1N24 (unchanged)
```

- Either a person in the protective field (OSSD off) or a pressed E-stop removes 24 V from HWTO1 and
  HWTO2 of both drivers: STO.
- **The E-stop needs a third NC contact block** (pole 3) for DI09. The two existing NC poles carry
  the HWTO channels and are not shared with the PC input.
- **Nothing latches the E-stop in hardware.** Twisting the button out closes HWTO again. The software
  keeps the drives unpowered until the yellow Reset is pressed (`panel.estop_signal_enabled` true,
  `amr_base/emergency.py`), and motion still needs Start. This is not a safety-rated restart interlock.
- **EDM is not monitored.** Driver pins 14 (EDM−) and 28 (EDM+) are not connected. A welded or shorted
  HWTO channel is not detected.
- **No speed or standstill monitoring.** The safely-limited speed (1.1 m/s in AUTO) and the standstill
  check of the FX3-MOC0 are gone with it. Nothing replaces them in hardware.
- Check on the bench: the drivers' HWTO inputs accept the nanoScan3 OSSD test pulses (Oriental Motor
  BLV-R manual, HWTO section; SICK nanoScan3 operating instructions, OSSD test pulses), and the OSSD
  output current covers two HWTO inputs per channel.
- Whether this circuit meets the site's required performance level (ISO 3691-4, ISO 13849-1, IEC 60204-1)
  is a risk-assessment decision.

### Controls that went to the PLC

| Device | Before | Now |
|---|---|---|
| E-stop (-SJ1), 2 NC + **1 NC added** | NC1/NC2 as X1→I1, X2→I2 | NC1/NC2 in the HWTO channels (above); NC3 1P24 → DI09 |
| RESET push-button (-SJ3), 2 NO | pole 1 → PLC I8, pole 2 → DI01 | pole 2 → DI01 only; pole 1 not connected |
| MANUAL/AUTO selector (-SJ4), 2 NO | pole 1 → PLC I7, pole 2 → DI02 | pole 2 → DI02 only; pole 1 not connected |
| Driver EDM− (pin 14) | → PLC I3 / I4 | not connected |

### Safety lidars (sheet 03)

- **SAFETY LIDAR 01** (-BG1, front): SICK nanoScan3 Core I/O **NANS3-AAAZ30AN1**, system plug **NANSX-AAABAEZZ1**.
  - Power and OSSD: M12 8-pin, cable SICK YF2A18-050UA5XLEAX (open end). Pin 1 = +24 V (1P24), pin 3 = 0 V (1N24), pin 2 = OSSD1.A → E-stop NC pole 1 → HWTO1+, pin 4 = OSSD1.B → E-stop NC pole 2 → HWTO2+.
  - Ethernet (scanner data only, not safety): cable SICK YM2D24-020PN1MRJA4 (M12 D-coded → RJ45) to the IPC port **enp1s0**.
- **SAFETY LIDAR 02** (-BG2, rear): **NOT FITTED** in this revision.

---

## 3. Removed: drive monitor FX3-MOC0 and safety encoders

The FX3-MOC0 (-KE5) and the two SICK DFS60S-BAOL01024 safety encoders (-BG5, -BG6) on the wheel shafts
are removed with the safety PLC. Wheel speed is read only from the drivers' own motor encoders over CAN,
which are not safety rated.

---

## 4. Digital IO module (-KE4, CKDZ-IoT CK-TP5162, 16 DI / 16 DO, Ethernet)

Sheets 03, 08, 09. Field wiring is AWG22 blue, except the Ethernet and pendant cables. The terminal layout of the CK-TP5162 is not documented here; sheet 09 shows it as a simplified block.

The audio horn (-PJ1, sheet 03, PATLITE BK-24AE-K) is powered from 1P24 / 1N24. Its COM is jumpered to 1N24 at the horn; a sound plays while its sound input is connected to COM, which DO0 / DO1 do.

### Supply and Ethernet

| Port | Goes to |
|---|---|
| 24V | 1P24 |
| 0V | 1N24 |
| PE | not connected |
| Ethernet IN | **IPC** (-KE3) port **enp2s0** |
| Ethernet OUT | **RFID reader** (-BG4, Chafon CF821, 12 V) |

### Digital inputs

COM0 is tied to 1P24. Each input DI00–DI07 is a normally-open contact that pulls the input to 1N24 when pressed.

| Input | Device | Notes |
|---|---|---|
| DI00 | **PB START** (-SJ2, green) | Other side to 1N24 |
| DI01 | **PB RESET** (-SJ3, yellow), pole 2 (NO) | Pole 1 has no destination since the safety PLC was removed |
| DI02 | **MANUAL/AUTO selector** (-SJ4), pole 2 (NO) | Pole 1 has no destination since the safety PLC was removed |
| DI03 | Pendant **FORWARD** (-SJ6, NO) | Pendant = 4 × 1NO direction buttons, all sharing one 1N24 return |
| DI04 | Pendant **REVERSE** (-SJ7, NO) | |
| DI05 | Pendant **LEFT** (-SJ8, NO) | |
| DI06 | Pendant **RIGHT** (-SJ9, NO) | |
| DI07 | not used | |
| DI08 | **MANUAL ARM** (-SJ5), on the **pendant** | Black selector switch, 2 positions OFF / ON, 1 NC (contact 11-12). **Not an emergency stop.** 1P24 → 11-12 → DI08 (COM1 group, COM1 = 1N24). ON (contact closed) = 24 V on DI08 = drives on in MANUAL; OFF = drives off. Terminal-block numbers for its two cores: «TB?». The software reads it as Manual Arm (`profiles/agv-01.json` di_names[8]). |
| DI09 | **ESTOP OK**: E-stop (-SJ1) NC pole 3 | COM1 group: 1P24 → NC pole 3 → DI09. HIGH = E-stop released; LOW = pressed or wire broken. Profile `panel.di_estop: 9`, `estop_active_high: false`, `estop_signal_enabled: true`. Informational, not a safety function: the stop is the other two poles on HWTO. |
| DI0A–DI0F | not used | |
| COM0 | 1P24 | Common for DI00–DI07 |
| COM1 | 1N24 | Common for DI08–DI0F |

Pendant cable: Delta 8 × 0.5 mm², 7 cores used = common (1N24) + 4 direction buttons (DI03–DI06) + 2 for MANUAL ARM (1P24 and DI08).

### Digital outputs

Each output closes to the common C of its pair.

| Output | Status |
|---|---|
| DO0 | **Audio horn 01, sound 1 (movement)** (closes 1N24 onto the horn's sound 1 input) |
| DO1 | **Audio horn 01, sound 2 (alarm)** (closes 1N24 onto the horn's sound 2 input) |
| DO2–DO7 | **Spare, nothing connected.** Only the commons are wired (below). |
| DO8–DOF | Not wired. The software also switches DO8 with motion; nothing is connected to it. |

| Output common | Goes to |
|---|---|
| C of DO0 / DO1 | 1N24 |
| C of DO2 / DO3 | 1P24 |
| C of DO4 / DO5 | 1N24 |
| C of DO6 / DO7 | 1N24 |

---

## Wire markers

The sheets use the marker names of circuit diagram page 76. Without the safety PLC, X1, X2, ESTOP1, ESTOP2, the PLC-side MANUAL and RESET and EDM-L, EDM-R are gone; OSSD1, OSSD2 now run to the E-stop, then HWTO1, HWTO2. Still used: DI00–DI06, DI08, DI09, DO0, DO1, CAN H, CAN L, CAN GND. A conductor on a potential carries the potential name (1P24, 1N24, 2P48 …). Changed on 2026-11-15 to match: the E-stop return wires were I1 / I2, the driver network-supply ends were NET-VIN-01 / NET-GND-01 and -02.

Wire colours and terminal-block numbers on the sheets are as built (48 V red, safety orange, control blue; TB01–TB71). The IEC set shows the planned colours and no terminal numbers.

## Things the sheets do not settle

- **Selector polarity.** Sheet 08 labels the I7 line "MANUAL". The IEC set (page 40) takes the contacts as closed in MANUAL; the JIS sheet does not show it.
- **MANUAL ARM terminal blocks.** Its two cores in the pendant cable have no TB numbers yet («TB?» on sheet 09).
- **CAN far bus end.** Open, because the MLSE has no terminator «confirm».
- **CK-TP5162 terminal layout.** Not documented; sheet 09 draws a simplified block.
