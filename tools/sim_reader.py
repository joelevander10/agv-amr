"""
Fake TZS-RFID-T0030-B, to try the app without the reader.

  macOS / Linux : a virtual serial port is created; type the printed name
                  (e.g. /dev/ttys012) into the app's port box, 9600 baud.
  Windows       : no virtual ports - it listens on TCP instead; type
                  socket://127.0.0.1:7777 into the app's port box.
  Any OS        : python sim_reader.py --tcp 7777   forces the TCP mode.

A tag "passes under" the reader every few seconds; Load, Save and Set ID
answer like the real reader.
"""
import argparse
import os
import socket
import sys
import time

READ = bytes([0xAA, 0x55, 0x04, 0x00, 0x00, 0x01, 0xAB])
ACK = bytes([0xAA, 0x52, 0x04, 0x01, 0x00, 0x00, 0xAC])


class FakeReader:
    def __init__(self):
        self.params = [1, 2, 0, 10, 0, 102, 0, 0, 1, 0, 0, 12, 13, 14]   # CAN 250k node 102, broadcast 4 ms
        self.data8 = [0, 0, 0, 172, 0, 0, 0, 0]                           # ID the reader reports (last read / written)
        self.on_tag = list(self.data8)                                    # ID stored on the simulated tag
        self.was_present = False
        self.buf = bytearray()
        self.t0 = time.time()

    def feed(self, data: bytes) -> bytes:
        self.buf += data
        out = bytearray()
        while True:
            i = self.buf.find(0xAA)
            if i < 0:
                self.buf.clear()
                break
            del self.buf[:i]
            if len(self.buf) >= 7 and bytes(self.buf[:7]) == READ:
                del self.buf[:7]
                out += bytes([0xAA, 0x55, 0x11, 0x01, 0x00] + self.params)
                print("  -> parameters sent", flush=True)
            elif len(self.buf) >= 20 and self.buf[1] == 0x54:
                p = list(self.buf[5:20])
                del self.buf[:20]
                self.params[2:11] = p[2:11]
                out += ACK
                print("  -> saved", self.params, flush=True)
            elif len(self.buf) >= 14 and self.buf[1] == 0x51:
                p = list(self.buf[5:14])
                del self.buf[:14]
                if self._present():
                    self.on_tag = p[0:8]          # written to the tag; reported after the next re-read
                else:
                    self.data8 = p[0:8]           # no tag: the reader only updates what it reports
                print("  -> tag ID written:", (p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3], flush=True)
                out += ACK
            elif len(self.buf) >= 2 and self.buf[1] not in (0x55, 0x54, 0x51):
                del self.buf[:1]
            else:
                break
        return bytes(out)

    def _present(self) -> bool:
        return (time.time() - self.t0) % 6 < 4

    def heartbeat(self) -> bytes:
        present = self._present()
        if present and not self.was_present:
            self.data8 = list(self.on_tag)  # tag came into the field: read its ID
        self.was_present = present
        d = self.data8                      # the real reader keeps the last ID when no tag is there
        return bytes([0xAA, 0x53, 0x29, 0x01, 0x00, 1 if present else 0, 22 if present else 0] + d + [0xAE])


def run_pty():
    import tty
    master, slave = os.openpty()
    tty.setraw(slave)
    print("Simulated reader on:  %s   (connect at 9600 baud, Ctrl+C to stop)" % os.ttyname(slave), flush=True)
    os.set_blocking(master, False)
    r = FakeReader()
    while True:
        try:
            data = os.read(master, 256)
        except (BlockingIOError, OSError):
            data = b""
        out = r.feed(data) + r.heartbeat()
        os.write(master, out)
        time.sleep(0.1)


def run_tcp(port):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    print("Simulated reader on:  socket://127.0.0.1:%d   (type that as the port, Ctrl+C to stop)" % port, flush=True)
    while True:
        conn, _ = srv.accept()
        print("  app connected", flush=True)
        conn.setblocking(False)
        r = FakeReader()
        try:
            while True:
                try:
                    data = conn.recv(256)
                    if data == b"":
                        break
                except (BlockingIOError, InterruptedError):
                    data = b""
                conn.sendall(r.feed(data) + r.heartbeat())
                time.sleep(0.1)
        except OSError:
            pass
        print("  app disconnected", flush=True)
        conn.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tcp", type=int, nargs="?", const=7777, help="listen on this TCP port instead of a virtual serial port")
    a = ap.parse_args()
    if a.tcp or sys.platform == "win32" or not hasattr(os, "openpty"):
        run_tcp(a.tcp or 7777)
    else:
        run_pty()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
