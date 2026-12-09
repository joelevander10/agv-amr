"""Local web server: serves the UI and a small JSON/SSE API."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import protocol as P
from . import inifile
from .device import CommandError, Lidar

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


class Hub:
    def __init__(self):
        self.clients = []
        self.lock = threading.Lock()
        self.logs = []
        self.last_scan = None
        self.last_areas = None
        self.last_status = None

    def publish(self, kind: str, data: dict):
        if kind == "log":
            self.logs.append(data)
            del self.logs[:-300]
            print("[%s] %s" % (data["t"], data["msg"]), flush=True)
        elif kind == "scan":
            self.last_scan = data
        elif kind == "areas":
            self.last_areas = data
        elif kind == "status":
            self.last_status = data
        msg = (kind, data)
        with self.lock:
            for q in list(self.clients):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    try:
                        # drop the oldest scan to make room
                        q.get_nowait()
                        q.put_nowait(msg)
                    except Exception:
                        pass

    def subscribe(self):
        q = queue.Queue(maxsize=400)
        with self.lock:
            self.clients.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)


HUB = Hub()
LIDAR = Lidar(HUB.publish)
SHUTDOWN = threading.Event()


def run_bg(fn, *a):
    def wrap():
        try:
            fn(*a)
        except CommandError as e:
            LIDAR.log(str(e), "error")
        except Exception as e:
            LIDAR.log("Unexpected error: %s" % e, "error")
            traceback.print_exc()
    threading.Thread(target=wrap, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "LR1008/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    # ---------------------------------------------------------- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _err(self, msg, code=400):
        self._json({"ok": False, "error": msg}, code)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _check_origin(self) -> bool:
        # only accept API calls from our own page
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and not (origin.endswith("//" + host)):
            self._err("forbidden", 403)
            return False
        return True

    # ---------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._static("index.html", "text/html; charset=utf-8")
        if path == "/api/ports":
            return self._json({"ports": Lidar.list_ports(), "bauds": Lidar.BAUDS})
        if path == "/api/state":
            return self._json({"state": LIDAR.snapshot(), "logs": HUB.logs[-200:],
                               "areas": HUB.last_areas, "meta": meta()})
        if path == "/api/events":
            return self._events()
        self._err("not found", 404)

    def _static(self, name, ctype):
        p = os.path.join(WEB_DIR, name)
        with open(p, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _events(self):
        q = HUB.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            self._sse("state", LIDAR.snapshot())
            if HUB.last_areas:
                self._sse("areas", HUB.last_areas)
            last_ping = time.time()
            while not SHUTDOWN.is_set():
                try:
                    kind, data = q.get(timeout=1.0)
                    self._sse(kind, data)
                except queue.Empty:
                    pass
                if time.time() - last_ping > 10:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = time.time()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            HUB.unsubscribe(q)

    def _sse(self, kind, data):
        self.wfile.write(("event: %s\ndata: %s\n\n" % (kind, json.dumps(data))).encode("utf-8"))
        self.wfile.flush()

    # ---------------------------------------------------------- POST
    def do_POST(self):
        if not self._check_origin():
            return
        path = urlparse(self.path).path
        raw = self._body()
        try:
            if path == "/api/import/preview":
                cfg = inifile.parse_ini(raw)
                return self._json({"ok": True, "config": cfg.to_json(), "extras_complete": cfg.extras_complete()})
            if path == "/api/import":
                result = {"msg": None, "err": None}

                def progress(m):
                    LIDAR.log(m)
                    HUB.publish("progress", {"msg": m})
                try:
                    msg = LIDAR.import_ini(raw, progress)
                    HUB.publish("progress", {"msg": msg, "done": True})
                    return self._json({"ok": True, "msg": msg})
                except (CommandError, inifile.IniError) as e:
                    LIDAR.log("Import failed: %s" % e, "error")
                    HUB.publish("progress", {"msg": str(e), "done": True, "error": True})
                    return self._err(str(e))
            data = json.loads(raw.decode("utf-8") or "{}")
        except (inifile.IniError, ValueError) as e:
            return self._err(str(e))
        try:
            if path == "/api/connect":
                LIDAR.connect(data["port"], int(data["baud"]), data.get("protocol", "serial"))
                return self._json({"ok": True})
            if path == "/api/disconnect":
                LIDAR.disconnect()
                return self._json({"ok": True})
            if path == "/api/monitor":
                LIDAR.set_monitoring(bool(data.get("on")))
                return self._json({"ok": True})
            if path == "/api/areas/reload":
                LIDAR.reload_areas()
                return self._json({"ok": True})
            if path == "/api/areas/save":
                res = LIDAR.save_areas(data["items"])
                return self._json({"ok": all(r.get("ok") for r in res) and len(res) == len(data["items"]), "results": res,
                                   "areas": [a.to_json() for a in LIDAR.areas]})
            if path == "/api/areas/validate":
                errs = []
                for it in data["items"]:
                    pts = [(int(p[0]), int(p[1])) for p in it["points"]]
                    if int(it["shape"]) == P.SHAPE_POLYGON:
                        pts = P.sort_polygon(pts)
                    try:
                        P.encode_area(int(it["code"]), int(it["shape"]), pts)
                    except P.AreaError as e:
                        errs.append({"code": it["code"], "error": str(e)})
                return self._json({"ok": not errs, "errors": errs})
            if path == "/api/params/get":
                return self._json({"ok": True, "params": LIDAR.get_params()})
            if path == "/api/params/set":
                msg = LIDAR.set_param(data["name"], data)
                return self._json({"ok": True, "msg": msg})
            if path == "/api/export":
                body = LIDAR.export_ini(bool(data.get("chinese", True)))
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="%sTemp-LR-1008.ini"' % ("C" if data.get("chinese", True) else "E"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/quit":
                self._json({"ok": True})
                threading.Thread(target=shutdown, daemon=True).start()
                return
            return self._err("not found", 404)
        except CommandError as e:
            return self._err(str(e))
        except KeyError as e:
            return self._err("missing field %s" % e)
        except Exception as e:
            traceback.print_exc()
            return self._err("internal error: %s" % e, 500)


def meta():
    return {"layers": P.LAYER_NAMES, "widths": P.DETECTION_WIDTHS_MM, "response_ms": P.RESPONSE_TIMES_MS,
            "colors": P.INDICATOR_COLORS, "level_types": P.LEVEL_TYPES, "max_distance": P.MAX_DISTANCE_CM}


_httpd = None


def shutdown():
    time.sleep(0.3)
    try:
        LIDAR.disconnect(quiet=True)
    except Exception:
        pass
    SHUTDOWN.set()
    if _httpd:
        _httpd.shutdown()


def serve(port: int = 8765, open_browser: bool = True):
    global _httpd
    last = None
    for p in range(port, port + 20):
        try:
            _httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError as e:
            last = e
    if _httpd is None:
        raise SystemExit("could not open a local port: %s" % last)
    _httpd.daemon_threads = True
    url = "http://127.0.0.1:%d/" % port
    print("LR-1008 configurator running at %s  (Ctrl+C to quit)" % url, flush=True)
    if open_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        _httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        SHUTDOWN.set()
        try:
            LIDAR.disconnect(quiet=True)
        except Exception:
            pass
