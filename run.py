#!/usr/bin/env python3
"""LR-1008 lidar configurator for Windows (also macOS / Linux).
Run:  double-click "Start LR-1008 Configurator.bat"   (or:  py run.py)
then use the page that opens in your browser."""
import os
import sys

# PyInstaller .exe: the bundled files live in sys._MEIPASS
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))

# Windows console: never crash on a log line the code page cannot show
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, "vendor"))  # bundled pyserial 3.5

if sys.version_info < (3, 7):
    sys.exit("Python 3.7 or newer is required")

from lr1008.server import serve  # noqa: E402

if __name__ == "__main__":
    port = 8765
    for a in sys.argv[1:]:
        if a.isdigit():
            port = int(a)
    serve(port, open_browser="--no-browser" not in sys.argv)
