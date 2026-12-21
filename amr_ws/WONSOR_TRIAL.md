# Trying the Wonsor LR-S005 lidar on the AMR QR

**Branch `amr-wonsor` only. This is a trial.** It stands in for the nanoScan3 in a separate
folder on the AMR, `~/agv_wonsor`. The normal code in `~/agv_can` (branch `amr-slam`) is not
touched, and going back is one command (step 8).

Source: *Wonsor LR-S005 Safety Laser Scanner User Manual* V1.01_20250808.

---

## What the branch changes

| Part | Change |
|---|---|
| `amr_base/wonsor_scan.py` | Reads the scanner's UDP packets (manual §6). Puts the packets of one revolution together and turns its angles into ROS angles (0 = forward, + = left). Pure Python, tested. |
| `amr_base/wonsor_node.py` | ROS node `wonsor_lidar`. Publishes **`/scan`** and **`/output_paths`** exactly like the nanoScan3 driver did, so mapping, localisation, the speed mux and the route executor need no change. |
| `amr_base/wonsor_dump.py` | Bench tool: shows the packets, the output bits and the nearest object with its angle. |
| `amr_bringup/config/wonsor.amr-qr-01.yaml` | The node's settings: IP, port, angle direction, which output bit is which. |
| `amr_bringup/launch/scanner.launch.py` | `AMR_LIDAR_MODEL=wonsor` starts `wonsor_node`. Anything else starts the SICK driver as before. |
| `deploy/amr.env` | `AMR_LIDAR_MODEL=wonsor` on this branch |
| `env/vehicle.sh` | Uses the folder it sits in, not always `~/agv_can`, so `~/agv_wonsor` runs its own code |
| `deploy/try-here.sh` | Runs this folder's stack in place of `amr.service` |

### Wonsor vs nanoScan3

| | nanoScan3 (now) | Wonsor LR-S005 |
|---|---|---|
| Scan angle | 275° | **270°** (45°…315°, forward = 180° in its own angles) |
| Angular step | 0.17° | **0.167°** |
| Accuracy | (see SICK data sheet) | **±30 mm** typical |
| Protective range | 3 m | **5 m** |
| Warning range | 10 m | **20 m** |
| Response time | as set in Safety Designer | **70 ms** at 2× sampling (n × 33.3 + 10 ms) |
| Safety rating | PL d, SIL 2, Type 3 | **PL d, Cat 3, SIL 2, Type 3** |
| Data | UDP 6060, SICK protocol | **UDP 2368, Wonsor protocol** |
| Address | 192.168.3.2 (own port) | **192.168.3.2**, sends to 192.168.3.10:2368 (set on the bench; factory 192.168.1.100) |
| Zones | Safety Designer | **4 zone groups**, each 2 protective + 1 warning (Wonsor PC software) |
| Power | 24 V | 24 V ±10 %, about 6 W (use a supply > 6 W) |

---

## Step 0: Bench test, scanner alone (no AMR)

Everything here runs on a laptop with Python 3. No ROS is needed, and macOS, Windows or Linux all
work. Do it before taking anything off the AMR.

**What you need:**
- a 24 V supply (> 6 W);
- the Ethernet cable, with a USB-Ethernet adapter for the laptop;
- a tape measure, a box, a flat wall;
- a multimeter or a 24 V lamp;
- the Wonsor PC software (from the supplier; the manual's screenshots are Windows) to set the zones.

**Wiring for the bench:**

| Wire | To |
|---|---|
| Brown | +24 V |
| Blue | 0 V |
| Purple-Black (IN1−) and Grey-Black (IN2−) | +24 V (zone group 0, manual §5) |
| Purple (IN1+) and Grey (IN2+) | 0 V |
| All others | Insulate each end separately |

**Laptop:**
- set the Ethernet adapter to the scanner's **host IP**, mask 255.255.255.0. The scanner sends
  its scans only to that address, port 2368:
  - factory scanner (192.168.1.100): laptop **192.168.1.10** (manual §7.2.1);
  - our scanner after the change (192.168.3.2): laptop **192.168.3.10**.

  If your Wi-Fi is on the same subnet, turn Wi-Fi off during the test;
- on a Mac: System Settings → Network → the USB LAN adapter → Details → TCP/IP → Manually;
- allow Python through the firewall when asked.

**Get the tool:** this repo on branch `amr-wonsor`. In GitHub Desktop: Current branch → `amr-wonsor`.

```bash
cd "AMR SLAM New Gen/amr_ws/src/amr_base"
python3 -m amr_base.wonsor_dump --selftest      # no scanner: must print an object at +90 deg
python3 -m amr_base.wonsor_dump                 # with the scanner
pip3 install matplotlib                         # once, for --plot
```

| # | Test | How | Pass when |
|---|---|---|---|
| 1 | **Data arrives** (the deciding test) | `wonsor_dump` | Lines with "1621 beams …" (or whatever your unit's count is) and about **30 scans/s**. "nothing received" with ping OK: see Step 4 |
| 2 | **Direction** | `wonsor_dump --at 0 --at 90` with a box 1 m ahead, then 1 m to the **left** | Ahead reads at 0°; left reads at **+90°**. If left reads −90°: `angle_sign: -1` |
| 3 | **Distance accuracy** | `--at 0`, scanner square to a flat wall at 1.000 / 3.000 / 5.000 m (tape) | Mean within about ±30 mm of the tape (manual: ±30 mm typical) |
| 4 | **Noise** | Same, read the "spread" over 100 scans | A few mm to about 10 mm on a light wall. Much more means a noisier map |
| 5 | **Surfaces** | `--at 0` against black cardboard, shiny metal, glass, a dark pallet at 2–3 m | Still returns (not "no return") and no large jumps. These are what your floor has |
| 6 | **The picture** | `wonsor_dump --plot`, walk around it | Walls straight, corners square, left is left, no phantom points |
| 7 | **Record for later** | `wonsor_dump --csv bench.csv` for 30 s | A file to compare with the nanoScan3 or to send me |
| 8 | **Zones and output bits** | Draw zones in the Wonsor software (protective about 1.0 m, warning about 1.8 m), write them, then watch `outputs` in `wonsor_dump` as a box moves in | One bit drops in the warning zone (= `ssd_bit`), another in the protective zone (= `ossd1_bit`) |
| 9 | **OSSD electrically** | Multimeter between Red (OSSD1A) and 0 V, and Yellow (OSSD1B) and 0 V | **24 V** clear, **0 V** with the box in the protective zone, on both. It comes back by itself when clear (auto restart) |
| 10 | **Response** | Box into the protective zone quickly | OSSD off within about 70 ms (2× sampling). A 24 V lamp on OSSD1A shows it |

If tests 1–6 pass, the scanner is fit for mapping and navigation; mount it (Step 1 onward).
If test 1 fails (no UDP data), ask the supplier how to turn on the Ethernet measurement output
before going further.

## Step 1: Mount it

- **Put it where the nanoScan3 is,** at the same height and facing forward, and keep the cable
  out of the scan plane. Then the lidar position in `vehicle.amr-qr-01.yaml` (`laser_x` 0.81 m)
  and the saved maps stay valid. If it sits elsewhere, measure it and change `laser_x` /
  `laser_yaw`.
- **Its 0° mark faces backwards:** forward is the scanner's 180° (manual §1.2). The cable comes
  out of the back.
- **The mounting is different:** 3 × M5 × 8 on the bottom (manual §3). A small adapter plate
  is needed.

## Step 2: Wire it (16-pin lead, manual §4.1)

| Pin | Colour | Signal | Connect to |
|---|---|---|---|
| 1 | Brown | 24 V DC | 24 V (> 6 W) |
| 2 | Blue | 0 V | 0 V |
| 3 / 4 | Red / Yellow | **OSSD1A / OSSD1B** (protective zone) | **The hardware stop:** the safety relay or the force-guided relays that cut the drives (see the E-stop discussion) |
| 5 / 6 | Red-Black / Yellow-Black | OSSD2A / OSSD2B | Unused (insulate each end separately; never join A and B) |
| 7 / 8 | Orange / Orange-Black | SSD1A / SSD1B (warning zone) | Optional: a spare DI on the CK5162E. The software reads it over the network anyway |
| 9 / 10 | Purple / Purple-Black | IN1+ / IN1− (zone select) | Zone group 0 = IN1+ 0 V and IN1− 24 V (manual §5). Wire it so, or select it in the software |
| 11 / 12 | Grey / Grey-Black | IN2+ / IN2− / Reset | Zone group 0: IN2+ 0 V, IN2− 24 V |
| 13 / 14 | White / White-Black | EDM1 / EDM2 | Only if EDM is turned on (the mirror contacts of the relays) |
| 15 / 16 | Blue-White / Red-White | CAN H / L | Not used |
| — | Shield | | Earth |

- **OSSDs are 24 V when clear and 0 V when something is in the zone** (≤ 250 mA each).
- The A and B outputs are pulsed off for ≤ 300 µs to self-test. Connect them only to an input
  made for OSSDs: a safety relay, or relay coils (which do not react to pulses that short).
- **For the trial, without the hardware stop wired:** run on blocks, or on the floor slowly
  (Manual / slow route speed), with a hand on the E-stop. The software stop (`/output_paths`)
  is not a safety function.

## Step 3: Configure the scanner (Wonsor PC software, manual §7)

1. Set your laptop to the scanner's host IP (**192.168.3.10** now; 192.168.1.10 for a factory
   scanner) / 255.255.255.0, cable it to the scanner, then **New** → pick the scanner. The top
   left must show the S/N, not "Offline Config", or nothing is written to the scanner.
2. **Inputs / outputs:**
   - **OSSD1** "immediate restart, no restart interlock". The AMR continues by itself after a
     lidar stop, as with the nanoScan3.
   - EDM only if it is wired.
   - Minimum off time 90 ms.
3. **Zone group (bank) 0**, drawn with the rectangle tool:

   | Zone | Size (at 0.70 m/s route speed) | Settings |
   |---|---|---|
   | **OSSD1, protective** (red) | About **1.0 m ahead**, body width + 0.1 m each side | Resolution 70 mm (leg), multi-sampling 2× |
   | OSSD2 | Not drawn (or the same as OSSD1) | |
   | **SSD, warning** (azure) | About **1.8 m ahead**, wider than the protective zone | |

   These are the same sizes as for the nanoScan3. Measure the real stopping distance at route
   speed afterwards; it must stay inside the protective zone.
4. **Confirm** → **Write to scanner** (password 123456 by default; change it).
5. **Network:** the Wonsor software has no IP setting. Use the scanner's own web page instead:
   open **http://<scanner-ip>** (http://192.168.1.100 from the factory), fill in **all** of
   Host1 IP & Port, DHCP off, LiDAR IP, Net Mask, Gateway, then **Set Networks** once. Power it off
   and on, move the laptop to the new host IP and open the page at the new address. Ours
   (2026-12-21): **LiDAR 192.168.3.2, mask 255.255.255.0, gateway 192.168.3.1, host
   192.168.3.10:2368**, the nanoScan3's addresses. Lost it? Wonsor software → Net Config
   Recovery → Reset (laptop on 192.168.1.10) puts it back to 192.168.1.100.

## Step 4: Network and bench check (service stopped, nothing moves)

1. Unplug the nanoScan3 and plug the Wonsor into **its Ethernet port** (the PC's
   192.168.3.10 port). Never both at once: they share 192.168.3.2.
   ```bash
   ping -c2 192.168.3.2
   ```
2. Get the code in its own folder and build it:
   ```bash
   cd ~
   git clone -b amr-wonsor https://github.com/joelevander10/agv-amr.git agv_wonsor
   cd ~/agv_wonsor/amr_ws
   source /opt/ros/jazzy/setup.bash
   colcon build --symlink-install
   ```
   About 5 minutes. `~/agv_can` is not touched.
3. Watch the packets:
   ```bash
   sudo systemctl stop amr.service
   source ~/agv_wonsor/amr_ws/install/setup.bash
   ros2 run amr_base wonsor_dump
   ```
   The first line names the byte order, the angular step and the scan points. After that, one
   line per second shows the output bits and the nearest object.

   - **Nothing arrives:** the scanner sends only to its "Host1 IP" (192.168.3.10:2368).
     `ip -br addr` must show 192.168.3.10 on the port it is plugged into. Check the scanner's
     settings at http://192.168.3.2. A factory-reset scanner is back at 192.168.1.100 and
     sends to 192.168.1.10: set it again on the web page (step 3.5).
   - **"bad packet … CRC32 mismatch"** on every packet: run it with `--no-crc`. If that works,
     set `check_crc: false` in `wonsor.amr-qr-01.yaml`.
   - **"not a Wonsor packet"**: something else is sending on port 2368; check the address.

## Step 5: Find the angle direction and the output bits (wonsor_dump running)

1. **Angle:**
   - Put a box about 1 m straight ahead: it must read near **0°**.
   - Put it about 1 m to the **left**: it must read near **+90°**.
   - If it reads −90°, set `angle_sign: -1.0`.
   - A few degrees off straight ahead: put the difference in `angle_offset_deg`.
2. **Output bits.** With nothing around, note the outputs, e.g. `0b0111`.
   - Box in the **warning** zone only: the bit that drops is the **SSD** → `ssd_bit`.
   - Box in the **protective** zone: the bit that drops next is **OSSD1** → `ossd1_bit` (OSSD2
     usually drops with it).
   - If the bits go **up** instead of down when something is in the zone, set
     `output_active_high: false`.
3. Edit `~/agv_wonsor/amr_ws/src/amr_bringup/config/wonsor.amr-qr-01.yaml` with what you found.
   With `--symlink-install` the edit is used at the next start, with no rebuild.

## Step 6: Run the stack from the trial folder

**A. In a terminal (simplest):**
```bash
~/agv_wonsor/amr_ws/deploy/try-here.sh
```
- It stops `amr.service` (the normal stack), then runs this folder's stack.
- **Ctrl-C** stops it. Then `sudo systemctl start amr.service` brings back the normal stack.
- Don't press **Restart** on the web page during the trial: that restarts the normal stack.

**B. As the service for a few days:**
```bash
sudo systemctl edit amr.service
```
Add these lines between the comment markers, save, then restart:
```
[Service]
Environment=AMR_WS=/home/amrslam/agv_wonsor/amr_ws
EnvironmentFile=/home/amrslam/agv_wonsor/amr_ws/deploy/amr.env
```
```bash
sudo systemctl restart amr.service
journalctl -u amr.service -f | grep -i wonsor
```
To go back: `sudo systemctl revert amr.service && sudo systemctl restart amr.service`.

The journal should say `AMR_LIDAR_MODEL=wonsor: Wonsor LR-S005 …` and
`listening on UDP 0.0.0.0:2368 …`.

## Step 7: Checks with the stack running

| Check | How | Pass when |
|---|---|---|
| Scan arrives | Maps → New map (live scan), or `ros2 topic hz /scan` | About 30 Hz, walls in the right place (left on the left) |
| Fields reach the software | `ros2 topic echo /output_paths --field status` | Clear `[true, true]`; box in warning zone `[false, true]`; protective `[false, false]` |
| Warning slows AUTO | Run a route on blocks, put a box in the warning zone | Wheels drop to half speed |
| Protective stops | Box in the protective zone | Run goes `BLOCKED` "lidar stop" and resumes by itself when clear |
| Hardware stop | Same, with the OSSD wired to the drive cut | Wheels stop **even with `amr.service` stopped** |
| Localisation on the old map | Run page: initial pose, Confirm | `Can confirm YES` (≥ 60 %), scan on the walls |
| Localisation while driving | 10 loops of a route | No `LOC_JUMP`. Compare Edit areas → Localisation quality with the nanoScan3's |
| Stopping distance | Box ahead at route speed | Stops before it, inside the protective zone |

If localisation is clearly worse on the old map (the two lidars see slightly differently),
make a **new map with the Wonsor** under another map id and compare.

## Step 8: Going back to the nanoScan3

1. Ctrl-C the trial (A), or `sudo systemctl revert amr.service` (B).
2. Unplug the Wonsor and plug the nanoScan3 back in, on its own port, at 192.168.3.2.
3. `sudo systemctl start amr.service` (or restart).

`~/agv_can` was never changed. Delete `~/agv_wonsor` when you're done with the trial.

---

## Not known yet (the manual does not say; check on the bench)

- **Byte order.** Detected from the first two bytes. `wonsor_dump` prints it.
- **Which output-status bit is which output,** and whether it follows the OSSD itself or the
  zone (step 5).
- **The CRC byte order.** Both orders are accepted.
- **Angle direction.** Assumed counter-clockwise seen from above (the reflector turns that
  way). Check it in step 5.
- **The timestamp.** The scan is stamped when it arrives at the PC (the scanner's own clock is
  not synchronised).
