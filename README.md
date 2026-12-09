# LR-1008 Configurator for Windows

Configures the Wonsor LR-1008 safety lidar over its serial / Type-C port (same commands as the
vendor's "激光雷达参数配置软件 V1.1.25"). The app runs in your web browser.

## Start it

**With the .exe (no Python needed):** double-click **LR-1008 Configurator.exe**.

**From this folder (needs Python 3.7+):**
1. Install Python once from https://www.python.org/downloads/windows/ and tick **"Add python.exe to PATH"**.
2. Double-click **Start LR-1008 Configurator.bat**. A black window opens and your browser shows the app.
   Keep the black window open; close it to quit.

pyserial is bundled in `vendor\`, so nothing else has to be installed.

## Connect the lidar

1. Plug the lidar's USB-serial adapter (or Type-C cable) into the PC.
2. Find its port: **Device Manager -> Ports (COM & LPT)**, e.g. `USB-SERIAL CH340 (COM5)`.
   - No port, or a yellow "!": install the adapter's driver (CH340 / CH341, CP210x or FTDI, by the chip on the adapter).
3. In the app pick that **COM** port, the baud rate and the protocol (Serial or Type-C), then **Connect**.
   - "Access is denied": another program (the vendor tool, a terminal) has the port open. Close it.

## What it does

| Vendor tool | Here |
|---|---|
| Connect (serial / Type-C) | Toolbar: port, baud, protocol, Connect |
| Start / Pause, Monitor / Edit | Start / Pause, Monitor / Edit |
| Disp Line / Disp Point | Line / Points (beams with no return are gaps in Line view) |
| 16 area groups x outer/middle/inner, rectangle / sector / polygon | Sidebar: area group and layers; Edit mode, then **Save group to lidar** |
| Setting (detection width, recovery delay, response time, sensitivity, ...) | **Settings** |
| Region import / export (AreaConfig.ini) | **Import / Export** (files work in the vendor tool too) |
| Input / output lamps, work area, error code | Sidebar: Device |

Coordinates are in cm (X right, Y forward), angles -45 ... 225 deg, range up to 2500 cm,
polygons up to 16 vertices. Import writes all 48 areas and the lidar must be restarted afterwards.
Firmware upgrade, network settings and factory parameters are not included.

Always check the protective fields on the real vehicle after changing them.

## Build the .exe yourself (optional)

On a Windows PC with Python, double-click **build_exe.bat**. The result is `dist\LR-1008 Configurator.exe`.
