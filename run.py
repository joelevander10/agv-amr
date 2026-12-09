"""Entry point for the Windows .exe / "Start TZBOT RFID Tool.bat" (also works on macOS / Linux).
python run.py [--port 8766] [--no-browser] [--auto-exit 20]"""
import os
import sys

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, "vendor"))          # bundled pyserial 3.5

# Windows console: never crash on a log line the code page cannot show
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

from rfidtool.server import main  # noqa: E402

if __name__ == "__main__":
    args = sys.argv[1:]
    if getattr(sys, "frozen", False) and not any(a.startswith("--auto-exit") for a in args):
        args += ["--auto-exit", "20"]                       # .exe: quit when the window is closed
    main(args)
