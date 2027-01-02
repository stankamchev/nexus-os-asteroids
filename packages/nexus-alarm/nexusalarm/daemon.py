# SPDX-License-Identifier: MIT
"""nexus-alarmd: waits for the next time, also while the phone sleeps, and rings.

One program holds the list, the kernel's wake-up timer and the sound, so nothing has to start at the decisive moment.
It waits without ever waking up by itself, and ends when nothing is set; the socket starts it again."""
import ctypes
import json
import os
import selectors
import signal
import socket
import struct
import subprocess
import sys
import time

from . import RUN, SOCKET, STATE
from .book import Book, Clock, Refused, log
from .sound import SAVED, Hold, Ringer

CLOCK_REALTIME_ALARM = 8
EARLY = 20     # wakes up this much earlier and stays awake
FAR = 180 * 86400
LINGER = 10    # seconds without anything set until it ends


class Waker:
    """The kernel's own alarm timers. They wake the phone and follow every change of the clock.

    There are two, because a timer that runs out while the phone is just falling asleep is lost until the next
    wake-up: then the second one, 20 seconds later, is still waiting and wakes it."""

    def __init__(self):
        flags = os.TFD_NONBLOCK | os.TFD_CLOEXEC
        try:
            self.fds = [os.timerfd_create(CLOCK_REALTIME_ALARM, flags=flags) for _ in "12"]
        except PermissionError:  # the tests
            log("not allowed to wake the phone: alarms only ring while it is awake")
            self.fds = [os.timerfd_create(0, flags=flags) for _ in "12"]
        self.change = os.timerfd_create(0, flags=flags)  # never runs out and wakes nothing: it tells when the clock was set

    def set(self, when, now):
        """None: nothing to wake for. The phone's clock chip counts to 2106 only, and with a time beyond that the
        kernel would refuse to sleep at all. So never further than half a year, and then again."""
        when = min(when, int(now) + FAR) if when else 0
        early = when - EARLY if when - EARLY > now else when
        for fd, t in zip(self.fds, (early, when)):
            os.timerfd_settime(fd, flags=os.TFD_TIMER_ABSTIME, initial=t)
        os.timerfd_settime(self.change, flags=os.TFD_TIMER_ABSTIME | os.TFD_TIMER_CANCEL_ON_SET, initial=1 << 33)

    def clear(self):
        for fd in (*self.fds, self.change):
            try:
                os.read(fd, 8)
            except OSError:  # not yet, or the clock was set
                pass


def watch_zone():
    """Tells when /etc/localtime is replaced: 07:00 is then another moment."""
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        log("changes of the time zone are not noticed")
        return None
    if libc.inotify_add_watch(fd, b"/etc", 0x80 | 0x100 | 0x200) < 0:  # moved here, created, deleted
        os.close(fd)
        log("changes of the time zone are not noticed")
        return None
    return fd


def publish(name, data):
    """In one step, so that nobody reads half a file. Left alone if nothing changed: others watch it."""
    path = f"{RUN}/{name}"
    text = None if data is None else json.dumps(data, ensure_ascii=False) + "\n"
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except FileNotFoundError:
        if text is None:
            return
    if text is None:
        return os.unlink(path)
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path + ".new", 0o644)
    os.replace(path + ".new", path)


class Daemon:
    def __init__(self, listener, uid, ringer=None):
        self.uid, self.listener = uid, listener
        self.book = Book(STATE, Clock())
        self.ringer = ringer or Ringer(uid)
        self.hold, self.waker = Hold(), Waker()
        self.sel = selectors.DefaultSelector()
        self.sel.register(listener, selectors.EVENT_READ, self.accept)
        for fd in (*self.waker.fds, self.waker.change):
            self.sel.register(fd, selectors.EVENT_READ, self.waker.clear)
        zone = watch_zone()
        if zone is not None:
            self.sel.register(zone, selectors.EVENT_READ, lambda: os.read(zone, 65536))
        self.told = 0  # notices already tried

    def turn(self):
        """Put everything in line with the list. Returns how long to wait at most, or 0 to end."""
        time.tzset()
        self.book.look()
        ringing, now, wake = self.book.ringing(), self.book.clock.now(), self.book.wake()
        near = bool(wake and wake - now <= EARLY + 5)
        self.waker.set(wake, now)
        # Sleep is held off before the next line that may take long.
        if ringing or near:
            self.hold.set(True)
        try:
            publish("ringing.json", ringing)
            publish("next.json", self.book.next())
        except OSError as e:
            log(f"cannot tell the screens: {e}")
        if ringing:
            self.ringer.start()
        else:
            self.ringer.stop()
            self.ringer.volume.back()
            if not near:
                self.hold.set(False)
        self.tell()
        if os.path.exists(SAVED) and not ringing and self.ringer.user.here():
            return 30  # the speaker was away, as in a call: try again while the phone is awake
        if self.book.wake() or (self.book.items and not self.book.ready()):
            return None
        return LINGER

    def tell(self):
        """Missed ones become notifications. Nobody there yet: the session asks for them when it starts."""
        n = len(self.book.notices)
        if n > self.told and self.ringer.user.here():
            for text in list(self.book.notices):
                try:
                    self.ringer.user.ask("notify-send", "-a", "Alarm clock", "-i", "alarm-symbolic", "--", text, timeout=5)
                except (OSError, subprocess.SubprocessError):
                    break
                self.seen(1)
        self.told = len(self.book.notices)

    def seen(self, n):
        del self.book.notices[:n]
        self.told = 0
        try:
            self.book.save()
        except OSError as e:
            log(f"the list cannot be saved: {e}")

    # -- orders
    def accept(self):
        c, _ = self.listener.accept()
        with c:
            c.settimeout(2)
            try:
                _, uid, _ = struct.unpack("3i", c.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid not in (0, self.uid, os.geteuid()):
                    return c.sendall(b'{"error": "only the phone\'s user may do that"}\n')
                data = b""
                while not data.endswith(b"\n") and len(data) < 8192 and (more := c.recv(4096)):
                    data += more
                c.sendall(json.dumps(self.answer(data), ensure_ascii=False).encode() + b"\n")
            except OSError as e:  # gone, or too slow
                log(f"order: {e}")

    def answer(self, data):
        b = self.book
        try:
            d = json.loads(data)
            do, kw = d["do"], d.get("with", {})
            plain = {"list": lambda: [b.shown(i) for i in b.items], "notices": lambda: b.notices, "seen": lambda n: self.seen(int(n))}
            if do in plain:
                return {"ok": plain[do](**kw)}
            order = {"add": b.add, "timer": b.timer, "remind": b.remind, "remove": b.remove, "switch": b.switch, "snooze": b.snooze, "stop": b.stop}[do]
        except (ValueError, LookupError, TypeError):
            return {"error": "That order is not understood."}
        try:
            r = order(**kw)
            b.save()
            return {"ok": [b.shown(i) for i in (r if isinstance(r, list) else [r])]}
        except Refused as e:
            return {"error": str(e)}
        except TypeError:
            return {"error": "That order is not understood."}
        except OSError as e:
            if do in ("stop", "snooze"):  # silence comes first
                log(f"the list cannot be saved: {e}")
                return {"ok": []}
            b.load()
            return {"error": f"It could not be saved: {e.strerror}"}

    def run(self):
        while True:
            wait = self.turn()
            events = self.sel.select(wait)
            if not events and wait == LINGER:
                return
            for key, _ in events:
                key.data()

    def end(self):
        self.ringer.stop()
        self.ringer.volume.back()
        self.hold.set(False)


def main():
    uid = int(os.environ.get("NEXUS_ALARM_UID", 1000))
    os.umask(0o022)
    if os.environ.get("LISTEN_FDS") == "1" and os.environ.get("LISTEN_PID") == str(os.getpid()):
        listener = socket.socket(fileno=3)
        os.set_inheritable(3, False)
    else:
        listener = socket.socket(socket.AF_UNIX)
        if os.path.exists(SOCKET):
            os.unlink(SOCKET)
        listener.bind(SOCKET)
        listener.listen(8)
    listener.setblocking(True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    d = Daemon(listener, uid)
    try:
        d.run()
    finally:
        d.end()
