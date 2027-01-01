# SPDX-License-Identifier: MIT
"""The little D-Bus this daemon needs, on asyncio. The usual bindings would double its memory."""
import asyncio
import os
import socket
import struct

from .report import acting_as

ALIGN = {"y": 1, "b": 4, "i": 4, "u": 4, "x": 8, "t": 8, "d": 8, "h": 4, "s": 4, "o": 4, "g": 1, "v": 1, "a": 4, "(": 8, "{": 8, "n": 2, "q": 2}
FMT = {"y": "B", "b": "I", "i": "i", "u": "I", "x": "q", "t": "Q", "d": "d", "h": "I", "n": "h", "q": "H"}


def split(sig):
    """First complete type of a signature, and the rest."""
    if sig[0] == "a":
        one, rest = split(sig[1:])
        return "a" + one, rest
    if sig[0] in "({":
        depth = 0
        for i, c in enumerate(sig):
            depth += (c in "({") - (c in ")}")
            if depth == 0:
                return sig[:i + 1], sig[i + 1:]
    return sig[0], sig[1:]


def types(sig):
    while sig:
        one, sig = split(sig)
        yield one


def put(buf, sig, v):
    while len(buf) % ALIGN[sig[0]]:
        buf.append(0)
    c = sig[0]
    if c in FMT:
        buf += struct.pack("<" + FMT[c], v)
    elif c in "so":
        b = v.encode()
        buf += struct.pack("<I", len(b)) + b + b"\0"
    elif c == "g":
        buf += bytes([len(v)]) + v.encode() + b"\0"
    elif c == "v":
        put(buf, "g", v[0])
        put(buf, v[0], v[1])
    elif c == "a":
        at = len(buf)
        buf += b"\0\0\0\0"
        while len(buf) % ALIGN[sig[1]]:
            buf.append(0)
        start = len(buf)
        for item in (v.items() if isinstance(v, dict) else v):
            put(buf, sig[1:], item)
        struct.pack_into("<I", buf, at, len(buf) - start)
    else:
        for one, item in zip(types(sig[1:-1]), v):
            put(buf, one, item)


def get(data, pos, sig, end="<"):
    a = ALIGN[sig[0]]
    pos = (pos + a - 1) // a * a
    c = sig[0]
    if c in FMT:
        return struct.unpack_from(end + FMT[c], data, pos)[0], pos + struct.calcsize(FMT[c])
    if c in "so":
        n = struct.unpack_from(end + "I", data, pos)[0]
        return data[pos + 4:pos + 4 + n].decode("utf-8", "replace"), pos + 5 + n
    if c == "g":
        n = data[pos]
        return data[pos + 1:pos + 1 + n].decode(), pos + 2 + n
    if c == "v":
        s, pos = get(data, pos, "g", end)
        return get(data, pos, s, end)
    if c == "a":
        n = struct.unpack_from(end + "I", data, pos)[0]
        a = ALIGN[sig[1]]
        pos = (pos + 4 + a - 1) // a * a
        stop, out = pos + n, []
        while pos < stop:
            item, pos = get(data, pos, sig[1:], end)
            out.append(item)
        return (dict(out) if sig[1] == "{" else out), pos
    out = []
    for one in types(sig[1:-1]):
        item, pos = get(data, pos, one, end)
        out.append(item)
    return tuple(out), pos


def message(serial, kind, sig="", body=(), **fields):
    buf = bytearray()
    for one, v in zip(types(sig), body):
        put(buf, one, v)
    codes = {"path": (1, "o"), "interface": (2, "s"), "member": (3, "s"), "destination": (6, "s")}
    head = [(codes[k][0], (codes[k][1], v)) for k, v in fields.items()]
    if sig:
        head.append((8, ("g", sig)))
    out = bytearray(struct.pack("<cBBBII", b"l", kind, 0, 1, len(buf), serial))
    put(out, "a(yv)", head)
    while len(out) % 8:
        out.append(0)
    return bytes(out + buf)


class Bus:
    """One connection. on_signal(member, body) is called for every signal matched."""

    def __init__(self, path, on_signal, uid=None, gid=None):
        self.path, self.on_signal, self.uid, self.gid = path, on_signal, uid, gid
        self.sock, self.serial, self.waiting, self.buf, self.fds = None, 0, {}, b"", []

    async def connect(self):
        loop = asyncio.get_running_loop()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        # The bus asks the kernel who connected, so the switch must cover connect().
        with acting_as(self.uid, self.gid):
            s.connect(self.path)
        s.setblocking(False)
        uid = str(self.uid if self.uid is not None else os.geteuid()).encode().hex()
        await loop.sock_sendall(s, b"\0AUTH EXTERNAL " + uid.encode() + b"\r\n")
        for reply, more in ((b"OK", b"NEGOTIATE_UNIX_FD\r\n"), (b"AGREE_UNIX_FD", b"BEGIN\r\n")):
            line = await asyncio.wait_for(loop.sock_recv(s, 512), 5)
            if not line.startswith(reply):
                s.close()
                raise ConnectionError("bus refused: " + line.decode("ascii", "replace").strip())
            await loop.sock_sendall(s, more)
        self.sock = s
        loop.add_reader(s, self._readable)
        await self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "Hello")
        return self

    async def match(self, rule):
        await self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s", (rule,))

    async def call(self, dest, path, iface, member, sig="", body=(), timeout=5):
        if not self.sock:
            raise ConnectionError("not connected")
        self.serial += 1
        n, loop = self.serial, asyncio.get_running_loop()
        fut = self.waiting[n] = loop.create_future()
        try:
            await loop.sock_sendall(self.sock, message(n, 1, sig, body, path=path, interface=iface, member=member, destination=dest))
            return await asyncio.wait_for(fut, timeout)
        finally:
            self.waiting.pop(n, None)

    def close(self):
        if self.sock:
            asyncio.get_running_loop().remove_reader(self.sock)
            self.sock.close()
            self.sock = None
        for f in self.fds:
            os.close(f)
        self.fds = []
        for fut in self.waiting.values():
            if not fut.done():
                fut.set_exception(ConnectionError("bus closed"))

    def _readable(self):
        try:
            data, fds, _, _ = socket.recv_fds(self.sock, 65536, 8)
        except BlockingIOError:
            return
        except OSError:
            data, fds = b"", []
        self.fds += fds
        if not data:
            self.close()
            self.on_signal("Disconnected", ())
            return
        self.buf += data
        while len(self.buf) >= 16:
            end = "<" if self.buf[:1] == b"l" else ">"
            size, serial, head = struct.unpack_from(end + "III", self.buf, 4)
            start = (16 + head + 7) // 8 * 8
            if len(self.buf) < start + size:
                break
            msg, self.buf = self.buf[:start + size], self.buf[start + size:]
            self._message(msg, start, end)

    def _message(self, msg, start, end):
        fields = dict(get(msg, 12, "a(yv)", end)[0])
        body, pos, data = [], 0, msg[start:]
        for one in types(fields.get(8, "")):
            v, pos = get(data, pos, one, end)
            body.append(v)
        kind = msg[1]
        fut = self.waiting.get(fields.get(5))
        if kind == 2 and fut and not fut.done():
            fut.set_result(body)
        elif kind == 3 and fut and not fut.done():
            fut.set_exception(RuntimeError(f"{fields.get(4)}: {body[0] if body else ''}"))
        elif kind == 4:
            self.on_signal(fields.get(3), body)

    def take_fd(self):
        return self.fds.pop(0) if self.fds else None
