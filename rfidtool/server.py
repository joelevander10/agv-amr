"""Local web server: the browser page is the app window."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import protocol as P
from .device import Reader, ReaderError

# PyInstaller .exe: bundled files live in sys._MEIPASS
WEB = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web")
READER = Reader()
LAST_POLL = [time.time()]
HTTPD = [None]
VERSION = "1.0 (port of RFIDToolCom V2.2)"


def meta():
    return {"bauds": P.BAUD_RATES, "can_rates": P.CAN_RATES, "cycles": P.CYCLES_MS,
            "interfaces": P.INTERFACES, "work_modes": P.WORK_MODES, "version": VERSION,
            "platform": sys.platform}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(WEB, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/meta":
            return self._send(200, meta())
        if path == "/api/ports":
            return self._send(200, {"ports": READER.list_ports()})
        if path == "/api/state":
            LAST_POLL[0] = time.time()
            return self._send(200, READER.state())
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad JSON"})
        try:
            if path == "/api/connect":
                READER.connect(body["port"], int(body.get("baud", 9600)))
                try:
                    READER.load()
                except ReaderError as e:
                    READER.note(str(e), "warn")
                return self._send(200, READER.state())
            if path == "/api/disconnect":
                READER.disconnect()
                return self._send(200, READER.state())
            if path == "/api/load":
                return self._send(200, {"params": READER.load()})
            if path == "/api/save":
                READER.save({k: int(v) for k, v in body.items()})
                return self._send(200, {"ok": True, "params": READER.params})
            if path == "/api/setid":
                READER.set_id(int(body["id"]))
                return self._send(200, {"ok": True})
            if path == "/api/quit":
                self._send(200, {"ok": True})
                threading.Timer(0.2, shutdown).start()
                return None
        except (ReaderError, KeyError, ValueError) as e:
            READER.note(str(e), "error")
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})


def shutdown():
    READER.disconnect(quiet=True)
    if HTTPD[0] is not None:
        HTTPD[0].shutdown()


def open_window(url: str) -> None:
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            if os.path.isdir("/Applications/%s.app" % app):
                subprocess.Popen(["/usr/bin/open", "-na", app, "--args", "--app=" + url,
                                  "--window-size=1080,880"])
                return
    if sys.platform == "win32":
        pf = [os.environ.get(k, "") for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for base in pf:
                exe = os.path.join(base, rel)
                if base and os.path.isfile(exe):
                    subprocess.Popen([exe, "--app=" + url, "--window-size=1080,880"])
                    return
    webbrowser.open(url)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rfidtool")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--auto-exit", type=float, default=0,
                    help="quit when the window has not polled for this many seconds (0 = never)")
    a = ap.parse_args(argv)

    httpd = None
    for p in range(a.port, a.port + 20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit("could not open a local port")
    httpd.daemon_threads = True
    HTTPD[0] = httpd
    url = "http://127.0.0.1:%d/" % httpd.server_address[1]
    print("TZBOT RFID Tool running at %s  (Ctrl+C to quit)" % url, flush=True)
    if not a.no_browser:
        threading.Timer(0.5, open_window, args=(url,)).start()
    if a.auto_exit > 0:
        LAST_POLL[0] = time.time() + 30                 # grace period while the window opens

        def watchdog():
            while True:
                time.sleep(2)
                if time.time() - LAST_POLL[0] > a.auto_exit:
                    print("Window closed - quitting", flush=True)
                    shutdown()
                    return
        threading.Thread(target=watchdog, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        READER.disconnect(quiet=True)


if __name__ == "__main__":
    main()
