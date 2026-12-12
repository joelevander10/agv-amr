# TZBOT RFID Tool for Windows

A rebuilt **RFIDToolCom V2.2** (2021.07.16) for the TZBOT **TZS-RFID-T0030-B** AGV RFID reader,
the same app as *TZBOT RFID Tool for Mac*. It sends exactly the same commands as the original
tool (taken from its decompiled code), and adds the AGV preset, AGV-style hex tag IDs and setting checks.
Its window opens in Edge (always on Windows 10/11) as an app window.

## Start it

1. Double-click **TZBOT RFID Tool.exe**. Nothing has to be installed (Python and pyserial are inside).
   Closing the window quits the app.
   - The first time, Windows SmartScreen may say "Windows protected your PC": click **More info → Run anyway**.
   - If the firewall asks: the app only listens on this PC (127.0.0.1), you can click Cancel.
2. Connect the reader's **RS232** (white TX, grey RX, blue GND) or **RS485** (yellow A, green B,
   blue GND) wires to a USB serial adapter, and give the reader 24 V (red +, blue 0 V).
   - RS232: the adapter's TX goes to the reader's RX and RX to TX.
   - The adapter needs its driver (CH340, CP210x, FTDI or PL2303). Check its COM number in
     **Device Manager → Ports (COM & LPT)**.
3. Choose the port (e.g. `COM3`), keep **9600** baud (the reader's default) and press **Connect**.
   The settings are loaded automatically.

If Connect works but Load gets no answer: check TX/RX (RS232) or A/B (RS485), the 24 V, and the baud rate.
If Connect says the port is busy, close the other program using it (RFIDToolCom, a serial terminal).

**Start TZBOT RFID Tool.bat** runs the same app from the source files with an installed Python 3.8+,
if you'd rather not use the .exe.

## What it does (same as the Windows tool)

| Windows tool | Here |
|---|---|
| Refresh, COM port, baud, Connect / DisConnect | Toolbar |
| Select Interface: Can / RS485 / RS232 Mode, Baudrate, Node ID | Reader settings |
| WorkMode: Broadcast / Poll / Trigger once, Cycle 4-100 ms | Reader settings |
| Load / Save | **Load** / **Save to reader** (Save is read back afterwards) |
| Act ID + RF strength bar | Tag under the reader: ID, AGV tag ID (hex), strength 0-28, data bytes |
| Set ID + Set | Write a new ID to the tag, as **AGV tag (hex)** (`00AC`) or decimal (`172`) |

Extras: **AGV preset** (CAN 500k, Broadcast, 4 ms) and warnings for settings that will not work
on the AGV (wrong CAN rate, Trigger once, RS485 4 ms at low baud).

## For the AGV KIM2A

- Settings: **CAN**, **500k**, a node ID that does not clash (e.g. 102), **Broadcast**, cycle 4 ms → **Save to reader**.
- Tag IDs: give every floor tag the number of the old Chafon tag it replaces, e.g. type `00AC`
  in **AGV tag (hex)** mode → written as 172. The AGV then sees tag `00AC` and the profile stays the same.

## Try it without the reader

Double-click **Reader Simulator.bat** (needs Python 3.8+). Then type `socket://127.0.0.1:7777`
into the port box, keep 9600 and press Connect. A fake tag passes under the "reader" every few seconds.

## Build the .exe yourself

GitHub Actions builds it on every push to this branch (`.github/workflows/build-exe.yml`). By hand:
`pip install pyinstaller pyserial` then
`pyinstaller --onefile --name "TZBOT RFID Tool" --icon app.ico --add-data "web;web" --paths vendor --hidden-import serial.urlhandler.protocol_socket run.py`

## Protocol (for your own scripts)

| | Frame |
|---|---|
| Read settings | `AA 55 04 00 00 01 AB` → `AA 55 11 01 00` + 14 bytes (`[2]` interface, `[3]` RS485 node, `[4..5]` CAN node, `[6]` 485 baud, `[7]` 232 baud, `[8]` CAN baud, `[9]` mode, `[10]` cycle) |
| Save settings | `AA 54 11 00 00 01 02 IF N485 CANH CANL B485 B232 BCAN MODE CYC 0C 0D 0E AC` → `AA 52 04 01 00 xx xx` |
| Write tag ID | `AA 51 0B 00 00 D1 D2 D3 D4 D5 D6 D7 D8 AC` (D1 = ID bits 31-24 … D4 = bits 7-0, D5-D8 = bits 63-32) → `AA 52 04 01 00 xx xx` |
| Tag (sent by the reader) | `AA 53 29 01 NODE STATE STRENGTH D1 … D8 AE` (STATE 1 = tag, 0 = none - the manual says the opposite, the real reader does this; STRENGTH 0-28; D1-D8 keep the last ID when no tag; ID = D1<<24 \| D2<<16 \| D3<<8 \| D4) |

Indexes: baud 0 9600 · 1 19200 · 2 38400 · 3 115200; CAN 0 125k · 1 250k · 2 500k · 3 1000k;
interface 0 CAN · 1 RS485 · 2 RS232; mode 0 Broadcast · 1 Poll · 2 Trigger once; cycle 0 4 · 1 10 · 2 20 · 3 40 · 4 100 ms.
The Windows tool resends each command every 100 ms until the answer arrives; so does this app (3 s timeout).
See `rfidtool/protocol.py`.
