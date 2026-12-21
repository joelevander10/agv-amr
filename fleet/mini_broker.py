"""A small MQTT 3.1.1 broker for the live simulation, so it runs with nothing but paho-mqtt installed.

    python3 -m fleet.mini_broker --port 1883

Enough for the station and the virtual AGVs: QoS 0 and 1 (QoS 2 is accepted and delivered as QoS 1),
retained messages, last will, + and # wildcards, keepalive. No TLS, no authentication (user name and
password are accepted and ignored), no persistent sessions. Not for the plant: use Mosquitto there.
"""

from __future__ import annotations

import argparse
import asyncio
import struct

CONNECT, CONNACK, PUBLISH, PUBACK, PUBREC, PUBREL, PUBCOMP = 1, 2, 3, 4, 5, 6, 7
SUBSCRIBE, SUBACK, UNSUBSCRIBE, UNSUBACK, PINGREQ, PINGRESP, DISCONNECT = 8, 9, 10, 11, 12, 13, 14


def matches(pattern: str, topic: str) -> bool:
    if topic.startswith("$") and pattern[:1] in ("+", "#"):
        return False
    p, t = pattern.split("/"), topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t) or (part != "+" and part != t[i]):
            return False
    return len(p) == len(t)


def _enc_len(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n % 128, n // 128
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _str(b: bytes, i: int):
    n = struct.unpack_from("!H", b, i)[0]
    return b[i + 2 : i + 2 + n], i + 2 + n


def _packet(ptype: int, flags: int, body: bytes) -> bytes:
    return bytes([(ptype << 4) | flags]) + _enc_len(len(body)) + body


def _publish(topic: str, payload: bytes, qos: int, retain: bool, pid: int) -> bytes:
    t = topic.encode()
    body = struct.pack("!H", len(t)) + t + (struct.pack("!H", pid) if qos else b"") + payload
    return _packet(PUBLISH, (qos << 1) | int(retain), body)


class _Client:
    def __init__(self, broker, reader, writer):
        self.b, self.r, self.w = broker, reader, writer
        self.id = ""
        self.subs: dict[str, int] = {}
        self.will = None
        self.keepalive = 0
        self.pid = 0
        self.closed = False

    def send(self, data: bytes):
        if not self.closed:
            self.w.write(data)

    def deliver(self, topic, payload, qos, retain=False):
        if qos:
            self.pid = self.pid % 65535 + 1
        self.send(_publish(topic, payload, qos, retain, self.pid))

    async def _read(self):
        h = await self.r.readexactly(1)
        n, mult = 0, 1
        while True:
            b = (await self.r.readexactly(1))[0]
            n += (b & 0x7F) * mult
            mult *= 128
            if not b & 0x80:
                break
        return h[0] >> 4, h[0] & 0x0F, await self.r.readexactly(n) if n else b""

    async def run(self):
        clean = False
        try:
            ptype, _f, body = await asyncio.wait_for(self._read(), 10)
            if ptype != CONNECT:
                return
            _proto, i = _str(body, 0)
            flags = body[i + 1]
            self.keepalive = struct.unpack_from("!H", body, i + 2)[0]
            i += 4
            cid, i = _str(body, i)
            self.id = cid.decode() or f"anon-{id(self)}"
            if flags & 0x04:
                wt, i = _str(body, i)
                wp, i = _str(body, i)
                self.will = (wt.decode(), wp, (flags >> 3) & 3, bool(flags & 0x20))
            self.b.attach(self)
            self.send(_packet(CONNACK, 0, b"\x00\x00"))
            while True:
                timeout = self.keepalive * 1.5 if self.keepalive else None
                ptype, flags, body = await asyncio.wait_for(self._read(), timeout)
                if ptype == PUBLISH:
                    qos, retain = (flags >> 1) & 3, bool(flags & 1)
                    t, i = _str(body, 0)
                    pid = None
                    if qos:
                        pid = struct.unpack_from("!H", body, i)[0]
                        i += 2
                    self.b.publish(t.decode(), body[i:], min(qos, 1), retain)
                    if qos == 1:
                        self.send(_packet(PUBACK, 0, struct.pack("!H", pid)))
                    elif qos == 2:
                        self.send(_packet(PUBREC, 0, struct.pack("!H", pid)))
                elif ptype == PUBREL:
                    self.send(_packet(PUBCOMP, 0, body[:2]))
                elif ptype == SUBSCRIBE:
                    pid, i, granted, new = body[:2], 2, bytearray(), []
                    while i < len(body):
                        f, i = _str(body, i)
                        q = min(body[i], 1)
                        i += 1
                        self.subs[f.decode()] = q
                        granted.append(q)
                        new.append((f.decode(), q))
                    self.send(_packet(SUBACK, 0, pid + bytes(granted)))
                    for f, q in new:
                        for topic, (payload, rq) in list(self.b.retained.items()):
                            if matches(f, topic):
                                self.deliver(topic, payload, min(q, rq), retain=True)
                elif ptype == UNSUBSCRIBE:
                    i = 2
                    while i < len(body):
                        f, i = _str(body, i)
                        self.subs.pop(f.decode(), None)
                    self.send(_packet(UNSUBACK, 0, body[:2]))
                elif ptype == PINGREQ:
                    self.send(_packet(PINGRESP, 0, b""))
                elif ptype == DISCONNECT:
                    clean = True
                    return
                await self.w.drain()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            self.closed = True
            self.b.detach(self, publish_will=not clean)
            try:
                self.w.close()
            except Exception:  # noqa: BLE001
                pass


class Broker:
    def __init__(self):
        self.clients: dict[str, _Client] = {}
        self.retained: dict[str, tuple[bytes, int]] = {}

    def attach(self, c: _Client):
        old = self.clients.get(c.id)
        if old is not None and old is not c:
            old.closed = True
            old.w.close()  # same client id: the old session goes (its will is still published)
        self.clients[c.id] = c

    def detach(self, c: _Client, publish_will: bool):
        if self.clients.get(c.id) is c:
            del self.clients[c.id]
        if publish_will and c.will:
            self.publish(*c.will)

    def publish(self, topic, payload, qos, retain):
        if retain:
            if payload:
                self.retained[topic] = (payload, qos)
            else:
                self.retained.pop(topic, None)
        for c in list(self.clients.values()):
            q = max((sq for f, sq in c.subs.items() if matches(f, topic)), default=None)
            if q is not None:
                c.deliver(topic, payload, min(q, qos))

    async def serve(self, host="127.0.0.1", port=1883, started=None):
        srv = await asyncio.start_server(lambda r, w: _Client(self, r, w).run(), host, port)
        if started is not None:
            started.set()
        async with srv:
            await srv.serve_forever()


def run_in_thread(host="127.0.0.1", port=1883):
    """Start the broker on a daemon thread; returns once it listens (raises OSError if the port is taken)."""
    import threading  # noqa: PLC0415

    ready, err = threading.Event(), []

    def go():
        loop = asyncio.new_event_loop()
        started = asyncio.Event()

        async def main():
            task = asyncio.ensure_future(Broker().serve(host, port, started))
            done, _ = await asyncio.wait(
                {task, asyncio.ensure_future(started.wait())}, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                err.append(task.exception())
                ready.set()
                return
            ready.set()
            await task

        try:
            loop.run_until_complete(main())
        except Exception as e:  # noqa: BLE001
            err.append(e)
            ready.set()

    threading.Thread(target=go, daemon=True, name="mini-broker").start()
    ready.wait(5)
    if err:
        raise OSError(str(err[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    a = ap.parse_args()
    print(f"mini broker on {a.host}:{a.port}", flush=True)
    asyncio.run(Broker().serve(a.host, a.port))


if __name__ == "__main__":
    main()
