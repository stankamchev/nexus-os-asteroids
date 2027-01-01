# SPDX-License-Identifier: MIT
"""Stutter: holes in the motion while a finger scrolls, and in the glide after it.
A screen that stands still draws nothing, and that is fine. So a hole only counts when there was motion
before and after it, and when something was really busy meanwhile."""
import array
import fcntl
import os
import re
import struct
from collections import Counter, deque

STEP = 0.05    # seconds between two looks: six pictures at 120 Hz
SPAN = 60      # seconds over which an app is judged
LIMIT = 10     # % of the motion that may be lost
ENOUGH, HOLES, SLOW = 3.0, 3, 15  # seconds of motion, and the number of holes or slow looks, before anything is said
PROOF = 10.0   # seconds of smooth scrolling that show a case is over
BUSY = (("memory", 0.2), ("io", 0.3), ("cpu", 0.3), ("gpu", 0.6), ("app", 0.6))  # share of a hole that explains it
WHY = {"cpu": "the processor has too much to do", "memory": "memory is short", "io": "storage is too slow",
       "gpu": "the graphics can't keep up", "app": "the program itself is too slow"}


class Touch:
    """Whether a finger is down and whether it moved. Never where: the kernel keeps back everything else,
    and the value of a position is thrown away unread."""
    SET_MASK = 0x40104593
    KEY, ABS, BTN_TOUCH, MOVES = 1, 3, 0x14A, (0x35, 0x36)

    def __init__(self, path):
        self.fd, self.down = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), False
        try:
            self._only(0, 8, (self.KEY, self.ABS))
            self._only(self.KEY, 96, (self.BTN_TOUCH,))
            self._only(self.ABS, 8, self.MOVES)
        except OSError:
            os.close(self.fd)
            raise

    def _only(self, kind, size, codes):
        bits = bytearray(size)
        for c in codes:
            bits[c // 8] |= 1 << c % 8
        a = array.array("B", bits)
        fcntl.ioctl(self.fd, self.SET_MASK, struct.pack("IIQ", kind, size, a.buffer_info()[0]))

    def read(self):
        """How often it moved since the last look."""
        moves = 0
        while True:
            try:
                data = os.read(self.fd, 24 * 256)
            except BlockingIOError:
                return moves
            for kind, code, value in struct.iter_unpack("16xHHi", data):
                if kind == self.KEY and code == self.BTN_TOUCH:
                    self.down = value != 0
                elif kind == self.ABS:
                    moves += 1

    def close(self):
        os.close(self.fd)


def touchscreen(fs, name=r"(_ts|touch|goodix|fts)"):
    """The event device of the built-in touchscreen, or None."""
    for d in fs.glob("/sys/class/input/event*"):
        if re.search(name, (fs.read(d + "/device/name") or "").lower()) and int((fs.read(d + "/device/properties") or "0").split()[-1], 16) & 2:
            return "/dev/input/" + d.rsplit("/", 1)[1]
    return None


class Eye:
    """One look: pictures drawn, and seconds of waiting and work since the last one."""

    def __init__(self, fs, crtc, procs, mine):
        """mine: {process: who it belongs to}, the app in front and the programs that draw the screen"""
        self.fs, self.crtc, self.procs, self.mine = fs, crtc, procs, mine
        self.clients = {}
        for p in mine:
            for fd in procs.gpu_fds(p):
                m = re.search(r"drm-client-id:\s*(\d+)", fs.read(f"/proc/{p.pid}/fdinfo/{fd}") or "")
                if m:
                    self.clients.setdefault(m[1], (p, fd))
        self.count, self.old = None, {}
        self.work = Counter()  # who of them did how much
        self.gap, self.before = False, None
        self.look(0.0)

    def _since(self, key, value):
        old = self.old.get(key, value)
        self.old[key] = value
        return max(0, value - old)

    def look(self, t):
        """(pictures, load). Who worked costs the most to find out, so that is read every 0.2 s and around holes;
        in between the load is None."""
        # Without the line there was no refresh at all since the last look.
        m = re.search(r"total_framecount:(\d+)", self.fs.read(self.crtc) or "")
        now = int(m[1]) if m else self.count
        frames = now - self.count if self.count is not None else 0
        self.count = now
        span = t - self.before if self.before is not None else 0.0
        few = frames < 4
        if self.before is not None and not few and not self.gap and span < 0.2:
            return frames, None
        self.gap, self.before = few, t
        load = {"span": span}
        for kind, level in (("cpu", "some"), ("memory", "full"), ("io", "some")):
            m = re.search(level + r" .*total=(\d+)", self.fs.hot("/proc/pressure/" + kind) or "")
            load[kind] = self._since(kind, int(m[1]) if m else 0) / 1e6
        load["app"] = load["gpu"] = 0.0
        for p, who in self.mine.items():
            if self.procs.table.get(p.pid) is p:
                s = self._since(p.pid, self.procs.ticks_now(p)) / self.procs.hz
                load["app"] += s
                self.work[who] += s
        for client, (p, fd) in self.clients.items():
            m = re.search(r"drm-engine-gpu:\s*(\d+)", self.fs.read(f"/proc/{p.pid}/fdinfo/{fd}") or "")
            if m:
                s = self._since("gpu" + client, int(m[1])) / 1e9
                load["gpu"] += s
                self.work[self.mine[p]] += s
        return max(0, frames), load


def share(rows, kind):
    """How much of the time in these looks something waited or worked."""
    loads = [load for _, load in rows if load]
    return sum(x.get(kind, 0.0) for x in loads) / (sum(x["span"] for x in loads) or 1)


class Stroke:
    """One finger on the glass until it lifts and the glide ends."""

    def __init__(self):
        self.time = self.lost = self.longest = self.quiet = self.still = 0.0
        self.frames = self.holes = self.slow = self.moved = 0
        self.peak = 0.0
        self.why = Counter()
        self.hole, self.unsure = [], None

    def _lose(self, rows, lost, hole):
        """Count it if something explains it, else leave it out: the list may simply have ended."""
        cause = next((k for k, least in BUSY if share(rows, k) >= least), None)
        if not cause:
            return
        self.lost += lost
        self.why[cause] += lost
        if hole:
            self.time += lost
            self.holes += 1
            self.longest = max(self.longest, lost)
        else:
            self.slow += 1

    def step(self, dt, frames, moves, down, load):
        rate = frames / dt
        self.quiet = 0.0 if frames > 1 else self.quiet + dt  # a clock that ticks is no glide
        self.still = 0.0 if moves else self.still + dt
        if self.unsure:  # a glide goes on, while a page that loads something draws once or twice
            if rate >= 40:
                self._lose(*self.unsure, True)
            self.unsure = None
        if down:
            if moves < 2:  # it rests
                self.hole = []
                return
            self.moved += 1
        elif self.moved < 2:  # it was a tap
            return
        if not frames:
            if self.peak:
                self.hole.append((dt, load))
            return
        if self.hole and rate > 130:
            # More than the screen can show: the counter was late, and these belong to the looks before.
            late = dt + sum(d for d, _ in self.hole)
            if frames / late >= 60:
                dt, rate, self.hole = late, frames / late, []
        if self.hole:
            rows, lost = self.hole + [(dt, load)], sum(d for d, _ in self.hole)
            if down:
                self._lose(rows, lost, True)
            elif rate >= 60 and lost <= 0.6:
                self.unsure = (rows, lost)
            self.hole = []
        elif down and load and self.peak >= 95 and rate <= 0.55 * self.peak:  # half speed or less, where full speed was possible
            self._lose([(dt, load)], dt * (1 - rate / self.peak), False)
        self.peak = max(self.peak, min(rate, 120.0))
        self.time += dt
        self.frames += frames

    def over(self, down):
        """The glide has ended, or the finger just lies there."""
        return self.still > 2 if down else self.moved < 2 or self.quiet > 0.6 or self.still > 3


class Smooth:
    def __init__(self):
        self.seen = {}     # app -> strokes of the last minute
        self.good = {}     # app -> seconds of smooth scrolling since it last stuttered
        self.last = None   # for the screen
        self.fresh = [0, 0.0]  # frames and seconds since the black box last asked

    def add(self, t, key, name, s, work):
        if s.time < 0.1:
            return None
        self.fresh[0] += s.frames
        self.fresh[1] += s.time
        q = self.seen.setdefault(key, deque())
        q.append((t, s, work))
        lost = 100 * s.lost / s.time
        self.good[key] = 0.0 if lost >= LIMIT else self.good.get(key, 0.0) + s.time
        self.last = {"app": name, "fps": round(s.frames / s.time), "lost": round(lost), "time": round(t, 1)}
        v = self.verdict(t, key)
        return {**v, "key": key, "app": name} if v else None

    def verdict(self, t, key):
        """What is wrong with scrolling in this app, or None."""
        q = self.seen.get(key) or ()
        while q and q[0][0] < t - SPAN:
            q.popleft()
        time, lost, holes = sum(s.time for _, s, _ in q), sum(s.lost for _, s, _ in q), sum(s.holes for _, s, _ in q)
        if time < ENOUGH or (holes < HOLES and sum(s.slow for _, s, _ in q) < SLOW) or 100 * lost / time < LIMIT:
            return None
        why, work = Counter(), Counter()
        for _, s, w in q:
            why.update(s.why)
            work.update(w)
        cause = why.most_common(1)[0][0]
        return {"fps": round(sum(s.frames for _, s, _ in q) / time), "lost": round(100 * lost / time), "holes": holes, "seconds": round(time, 1),
                "longest_ms": round(1000 * max(s.longest for _, s, _ in q)), "cause": cause, "why": WHY[cause],
                "busiest": work.most_common(1)[0][0] if work else key}

    def proved(self, key):
        return self.good.get(key, 0.0) >= PROOF

    def take(self):
        """Pictures per second of the motion since the last call, or None without any."""
        (n, s), self.fresh = self.fresh, [0, 0.0]
        return round(n / s) if s >= 0.1 else None
