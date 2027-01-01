# SPDX-License-Identifier: MIT
"""perfguardd: watches the phone and answers on a local socket. It has no network access."""
import asyncio
import gc
import json
import os
import re
import resource
import signal
import socket
import struct
import sys
import time

from nexuscheck import after, repair, slot

from . import __version__, SOCKET, detect, prompt, redact, report, session, smooth, suspend, watch
from .baseline import STANDBY, Baseline, Profile, axes_of
from .battery import Battery
from .charger import Charger
from .dbus import Bus
from .fs import Fs
from .procs import Processes, is_critical
from .psi import Psi
from .ring import Ring
from .soc import Soc, guard
from .throttle import Throttle
from .unused import Unused
from .usage import Usage

STATE = "/var/lib/perfguard"
IDLE, ACTIVE, BURST = 5.0, 2.0, 1.0
QUIET = 15.0  # seconds between two looks at every process while nothing is going on
CALM = 1800  # a problem gone for this long is over
ALONE = "It went away by itself."
METHODS = ("get_snapshot", "get_processes", "get_battery_history", "get_usage", "calibrate_baseline", "generate_report", "throttle_target",
           "unthrottle_target", "dispatch_ai_prompt", "get_brief_line", "get_report", "list_reports", "close_case", "set_fine", "subscribe", "get_repair", "unsubscribe")


class Daemon:
    def __init__(self, fs=None, state=STATE):
        self.fs = fs or Fs()
        self.state = state
        self.psi, self.soc, self.battery = Psi(self.fs), Soc(self.fs), Battery(self.fs)
        self.procs, self.ring = Processes(self.fs), Ring()
        self.baseline, self.profile = Baseline(state + "/baseline.json"), Profile()
        self.detector, self.sleeps = detect.Detector(), suspend.SleepTracker()
        self.throttle = Throttle(self.procs)
        self.usage = Usage(state + "/usage.json", self.procs.hz)
        self.charger, self.hint = Charger(self.fs, state + "/charges.json"), None
        self.smooth, self.rough = smooth.Smooth(), []  # what was found while scrolling, for the next tick
        self.touch = None
        self.watch = watch.Watch()
        self.unused = Unused()
        try:
            self.unused.fine = set(json.load(open(state + "/fine.json")))
        except (OSError, ValueError, TypeError):
            pass
        self.open = None  # automatic cases still open: number -> [rule, culprit, title, calm since]
        self.windows, self.front = None, None  # process numbers
        self.session = None
        self.subscribers = set()
        self.now, self.stale = {}, False  # stale: the last tick did not look at the processes
        self.standby = None
        self.screen_info = {"hz": None, "app": None}
        self.last = {"battery": -99.0, "screen": -99.0, "gpu": -99.0, "session": -99.0, "groups": -99.0, "settle": -99.0, "usage": -99.0}
        self.brief = None
        self.guard = guard(self.fs)
        self.cost = (time.monotonic(), time.process_time(), 0.0)
        self.wake = asyncio.Event()
        self.calibrating = None
        self.system = None
        self.writing = asyncio.Lock()

    # measuring ---------------------------------------------------------------
    def watched(self):
        return bool(self.subscribers) and self.now.get("soc", {}).get("screen", True)

    def interval(self, t):
        if self.detector.pending(t):
            return BURST
        return ACTIVE if self.watched() else IDLE

    def measure(self, t):
        look = self.watched()
        psi = self.psi.sample(t)
        soc = self.soc.sample(t, full=look or not self.now)
        profile = self.profile.update(t, soc)
        mode = "standby" if not soc["screen"] else "idle" if profile == "idle" else "active"
        if t - self.last["battery"] >= (4 if look else 14):
            self.last["battery"] = t
            self.usage.note(self.battery.sample(t, mode))
            self.hint = self.charger.sample(time.clock_gettime(time.CLOCK_BOOTTIME), self.battery.last, *self.battery.raw) or self.hint
            self.battery.last["charger"] = self.charger.now
        bat = self.battery.last
        live = axes_of(psi, soc, bat, profile)
        score = self.baseline.score(profile, live)
        closer = look or self.detector.pending(t) or self.detector.near(t) or self.procs.restless or bool(self.rough) or self.watch.on or profile != self.now.get("profile")
        # Reading every process costs more than all the rest. In a quiet moment that can wait, but anything that moves quickly ends the quiet at once.
        self.stale = not (closer or profile not in ("idle", "standby") or any(score["axes"][a]["penalty"] > 0.1 for a in ("cpu", "mem", "io", "gpu"))
                          or self.procs.at is None or t - self.procs.at >= QUIET - 0.5 or t - min(self.last["usage"], self.last["groups"]) >= 30)
        if not self.stale:
            self.procs.sweep(t, detail=0.0 if look else 1.0)
        if (look or self.detector.pending(t)) and t - self.last["gpu"] >= 1.9:
            self.last["gpu"] = t
            self.procs.sample_gpu(t)
        if t - self.last["usage"] >= 30:
            self.last["usage"] = t
            if self.battery.last.get("discharging"):
                self.procs.sample_gpu(t)
                floor = self.baseline.targets["idle"]["ma"][0] if soc["screen"] else STANDBY["ma"]
                self.usage.step(t, time.clock_gettime(time.CLOCK_BOOTTIME), self.procs.table, self.owner, soc["screen"], floor)
            self.usage.save(t)
        # Sorting out who did what is half the work, so it waits until it can matter.
        if not self.stale and (closer or self.procs.restless or score["score"] < 90 or t - self.last["groups"] >= 30):
            self.last["groups"] = t
            self.procs.tight = min(1.0, max(0.0, (0.35 - 1 + soc["ram"]["used"] / (soc["ram"]["total"] or 1)) / 0.25))
            groups = self.grouped(bat)
            self.unused.step(t, groups, self.group_of(self.front), None if self.windows is None else {self.group_of(x) for x in self.windows})
        else:
            groups = self.now["groups"]
        worst = max(psi["cpu"]["some"]["live"], psi["memory"]["full"]["live"], psi["io"]["some"]["live"])
        self.ring.add(t, worst, bat.get("mw"), soc["gpu"]["mhz"], soc["temp"].get("soc"), self.smooth.take())
        self.now = {"psi": psi, "soc": soc, "battery": bat, "profile": profile, "score": score, "groups": groups, "live": live}
        self.throttle.expire(t)
        if self.calibrating is not None:
            self.calibrating.append(live)
        self.watch.note(t, self.now)
        found = self.detector.step(t, self.now) + self.stutters(t)
        # A limit that is broken anyway says it already.
        return found or [detect.after_incident(x) for x in self.watch.step(t, self.now, {self.group_of(x) for x in [self.front, *(self.windows or ())]})
                         if not any(r.active for r in self.detector.rules)]

    # repairs -----------------------------------------------------------------
    def mine(self):
        """For looking into the owner's folders with their rights."""
        return report.acting_as(self.session.uid, self.session.gid)

    def repaired(self, since):
        """The repair after which this began, or None."""
        r = after.before(since, self.session.home, acting=self.mine) if self.session else None
        return r and {**r, "text": after.words(r)}

    def look_for_repair(self, t):
        if self.session:
            with self.mine():
                self.watch.turn(t, slot.at_work(self.session.run + "/nexus-repair.json"))

    def undoable(self, r):
        """A case as it is shown: is the repair it may come from still in place?"""
        if r.get("after") and self.session:
            r["after"]["undone"] = after.undone(r["after"], self.session.home, acting=self.mine)
        return r

    # scrolling ---------------------------------------------------------------
    async def watch_touch(self):
        """Costs nothing until a finger comes down: the kernel wakes it."""
        loop = asyncio.get_running_loop()
        while True:
            path = smooth.touchscreen(self.fs)
            try:
                self.touch = smooth.Touch(path) if path else None
            except OSError as e:
                print("touchscreen:", e, file=sys.stderr, flush=True)
            if not self.touch or not self.soc.crtc:
                return
            try:
                while True:
                    down = asyncio.Event()
                    loop.add_reader(self.touch.fd, down.set)
                    try:
                        await down.wait()
                    finally:
                        loop.remove_reader(self.touch.fd)
                    await self.stroke(self.touch)
            except Exception as e:  # never at the cost of the rest
                print("scrolling:", repr(e), file=sys.stderr, flush=True)
                self.touch.close()
                await asyncio.sleep(30)

    async def stroke(self, touch):
        """Look 20 times a second, until the finger has left and the glide is over."""
        touch.read()
        if not touch.down or not self.now:
            return
        pid = await self.session.front() if self.session else None
        front = self.procs.table.get(pid)
        key, name = self.procs.key_of(front) if front else ("home", "the home screen")
        mine = {}
        for p in self.procs.table.values():
            if not p.kernel and (p.name in ("Hyprland", "nexus-shell") or front):
                k = self.procs.key_of(p)[0]
                if k == key or p.name in ("Hyprland", "nexus-shell"):
                    mine[p] = k
        # Android has a hundred processes in one group; the busy ones will do.
        mine = dict(sorted(mine.items(), key=lambda i: (i[0].pid == pid, i[0].name == "Hyprland", i[0].cpu, i[0].ticks), reverse=True)[:24])
        eye, s, at, lifted = smooth.Eye(self.fs, self.soc.crtc, self.procs, mine), smooth.Stroke(), time.monotonic(), False
        while True:
            await asyncio.sleep(smooth.STEP)
            t, moves = time.monotonic(), touch.read()
            if lifted and touch.down:
                break  # the next stroke
            lifted = not touch.down
            frames, load = eye.look(t)
            s.step(t - at, frames, moves, touch.down, load)
            at = t
            if s.over(touch.down):
                break
        found = self.smooth.add(t, key, name, s, eye.work)
        if found and not self.rough:
            self.rough.append(found)
            self.wake.set()

    def stutters(self, t):
        """Names who is behind it, with fresh figures. Once per app while its case is open."""
        out = []
        for f in self.rough:
            if any(c[0] == "smooth" and c[1] == f["key"] for c in (self.open or {}).values()) or not self.detector._ready(t, ("SMOOTH", f["key"])):
                continue
            groups = self.now["groups"]
            by = {"cpu": "cpu", "memory": "rss", "io": "io"}.get(f["cause"])
            g = by and self.detector.blame(groups, by) or next((g for g in groups if g["key"] == f["busiest"]), None)
            inc = detect.incident("PERF_SLOWDOWN", "smooth", f"Scrolling stutters in {f['app']}", f["lost"], smooth.LIMIT, "% lost", round(f["seconds"]), g)
            inc["scroll"] = {k: f[k] for k in ("app", "key", "fps", "lost", "holes", "longest_ms", "cause", "why")}
            inc["note"] = f"{f['why'][0].upper()}{f['why'][1:]}" + (f" \u00b7 {g['name']}" if g else "") + f" \u00b7 {f['lost']}% of the motion lost"
            out.append(inc)
        self.rough.clear()
        return out

    def owner(self, p):
        """(name, belongs to the system) for the battery list."""
        key, name = self.procs.key_of(p)
        return name, p.kernel or is_critical(p) or (key != "waydroid" and "/user.slice/" not in p.cgroup)

    def group_of(self, pid):
        p = self.procs.table.get(pid)
        return self.procs.key_of(p)[0] if p else None

    def grouped(self, bat):
        extra = None
        if bat.get("discharging") and bat.get("ma"):
            extra = max(0, bat["ma"] - self.baseline.targets["idle"]["ma"][0])
        return self.procs.groups(extra)

    def snapshot(self):
        n = self.now
        if self.last["groups"] < self.procs.at:
            n["groups"] = self.grouped(n["battery"])
            self.last["groups"] = self.procs.at
        groups = n["groups"]
        # Everything is in the picture: what does not fit by itself is added up.
        head, tail = groups[:28], groups[28:]
        for i, g in enumerate(head):
            g["throttled"] = g["pid"] in self.throttle.active
            g["psi"] = self.procs.stall(g["pid"]) if i < 8 or g["level"] != "OK" else None
        # Using the phone is no crime: a busy program is a culprit once the phone suffers from it.
        suffers = n["score"]["score"] < 85 or any(r.active for r in self.detector.rules)
        bad = next((g for g in groups if g["level"] != "OK" and g["unit"] != "perfguardd.service" and g["name"] != "perfguard-ui" and (suffers or g["level"] != "WARN")), None)
        return {"version": __version__, "time": time.time(), "profile": n["profile"], "score": n["score"], "psi": n["psi"], "soc": n["soc"],
                "battery": n["battery"], "groups": head, "rest": {"groups": len(tail), "pids": sum(g["pids"] for g in tail),
                "rss": sum(g["rss"] for g in tail), "impact": round(sum(g["impact"] for g in tail), 1)},
                "processes": len(self.procs.table), "culprit": bad, "unused": self.unused.list(groups, time.clock_gettime(time.CLOCK_BOOTTIME)), "ring": self.ring.last(30), "scroll": self.smooth.last, "standby": self.standby, "standby_ideal": STANDBY,
                "screen": self.screen_info, "guard": self.guard, "throttled": [a["told"] for a in self.throttle.active.values()], "brief": self.brief_line(),
                "calibrated": self.baseline.calibrated, "uptime": time.clock_gettime(time.CLOCK_BOOTTIME), "self": self.own_cost()}

    def own_cost(self):
        t, c = time.monotonic(), time.process_time()
        t0, c0, pct = self.cost
        if t - t0 >= 10:
            pct = 100 * (c - c0) / (t - t0)
            self.cost = (t, c, pct)
        rss = int((self.fs.read("/proc/self/statm") or "0 0").split()[1]) * resource.getpagesize() / (1 << 20)
        return {"cpu": round(pct, 2), "rss": round(rss, 1)}

    def brief_line(self):
        n = self.now
        if not n:
            return "PERF_GUARD \u2014 starting"
        s, b = n["score"], n["battery"]
        active = next((r for r in self.detector.rules if r.active), None)
        if active:
            g = self.detector.blame(n["groups"], active.blame)
            return f"PERF {s['score']}/100 \u2014 {active.title.lower()}" + (f" ({g['name']})" if g else "")
        if self.standby and self.standby.get("ma") and self.standby["ma"] - self.standby["error_ma"] > 100 and time.time() - self.standby["end"] < 43200:
            return f"SLEEP DRAIN \u2014 {self.standby['ma']:.0f} mA, should be {STANDBY['ma']}"
        drain = f" \u00b7 {b['rolling'].get('idle') or b['ma']} mA" if b.get("discharging") and b.get("ma") else ""
        return f"PERF {s['score']}/100 \u2014 " + ("nominal" if s["score"] >= 80 else "drifting") + drain

    # incidents ---------------------------------------------------------------
    async def output(self, *cmd):
        """Only for reports: nothing is started while merely watching."""
        try:
            p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError:
            return ""
        try:
            return (await asyncio.wait_for(p.communicate(), 8))[0].decode("utf-8", "replace")
        except asyncio.TimeoutError:
            p.kill()
            return ""

    async def logs(self, unit):
        """The last lines of the suspect's own log, or the kernel's."""
        if unit and re.fullmatch(r"[\w@.\\:-]+\.(service|scope)", unit):
            args = ["_SYSTEMD_UNIT=" + unit, "+", "_SYSTEMD_USER_UNIT=" + unit]
        else:
            args = ["-k"]
        for a in (args, ["-k"]):
            lines = (await self.output("journalctl", "--no-pager", "-q", "-b", "-n", "300", "-o", "short-monotonic", "--no-hostname", *a)).splitlines()
            # Audit records are noise here, and hide whole command lines in hex.
            lines = [x for x in lines if "audit: type=" not in x and "proctitle=" not in x and "kauditd_printk_skb" not in x][-30:]
            if lines or a == ["-k"]:
                return lines
        return []

    def store(self):
        home = self.session
        if not home:
            return report.Store(self.state + "/reports")
        return report.Store(home.home + "/.local/state/perfguard/reports", home.uid, home.gid)

    async def file(self, inc, standby=None, tell=True):
        inc.setdefault("after", self.repaired(time.time() - inc["sustained_s"]) if tell else None)
        if inc["rule"] == "after" and not inc["after"]:
            self.watch.over(inc["watch"])
            return None  # nothing was changed, or it is undone already
        async with self.writing:
            g = inc["culprit"] or {}
            # The suspect's busiest process first, then whatever else weighs most.
            pids = [g["pid"]] if g.get("pid") in self.procs.table else []
            pids += [r["pid"] for r in self.procs.listing(limit=12) if r["pid"] not in pids and r["unit"] != "perfguardd.service"]
            details = [d for d in (self.procs.detail(p) for p in pids[:5]) if d]
            logs = await self.logs(g.get("unit"))
            state = {**self.now, "ring": self.ring.last(30)}
            store = self.store()
            known = {**redact.identifiers(self.fs), **redact.modem(await self.output("mmcli", "-m", "any", "-K"))}
            r = report.build(store.next(), inc, state, details, logs, redact.Redactor(known), standby)
            path = store.write(r)
        print(f"case {r['case']}: {r['kind']} {r['rule']} {r['value']} {r['unit']}", flush=True)
        if tell and self.open is not None:
            self.open[r["case"]] = [r["rule"], report.about(r), r["title"], None]
        if tell and self.session:
            try:
                name = g.get("name", "unknown")
                extra = f", about {g['ma']} mA" if g.get("ma") else ""
                text = inc.get("note") or f"{name}{extra} \u00b7 {inc['value']:g} {inc['unit']}, limit {inc['limit']:g}"
                if inc["after"]:
                    self.session.undo[r["case"]] = after.undo(inc["after"])
                    text = text.rstrip(".") + ". " + inc["after"]["text"]
                await self.session.notify(r["case"], inc["title"], text,
                                          inc["kind"] != "PERF_SLOWDOWN" or r["score"]["score"] < 50)
            except (OSError, RuntimeError, asyncio.TimeoutError) as e:
                print("notification failed:", e, file=sys.stderr, flush=True)
        self.push({"event": "report", "case": r["case"]})
        return {"case": r["case"], "path": path}

    # sleep -------------------------------------------------------------------
    async def watch_sleep(self):
        """A delay lock makes logind wait for the 'before' picture."""
        where = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
        lock = None

        async def hold():
            nonlocal lock
            await self.system.call(*where, "Inhibit", "ssss", ("sleep", "PERF_GUARD", "Measure the sleep", "delay"))
            lock = self.system.take_fd()

        queue = asyncio.Queue()
        while True:
            try:
                self.system = await Bus("/run/dbus/system_bus_socket", lambda m, b: queue.put_nowait((m, b))).connect()
                await self.system.match("type='signal',sender='org.freedesktop.login1',interface='org.freedesktop.login1.Manager',member='PrepareForSleep'")
                await hold()
                while True:
                    member, body = await queue.get()
                    if member == "Disconnected":
                        raise ConnectionError("system bus went away")
                    if member != "PrepareForSleep":
                        continue
                    snap = suspend.snapshot(self.fs, self.battery)
                    if body[0]:
                        self.sleeps.sleep(snap)
                        if lock is not None:
                            os.close(lock)
                            lock = None
                    else:
                        self.usage.slept(self.sleeps.before, snap)
                        await self.woke(self.sleeps.wake(snap))
                        await hold()
            except (OSError, RuntimeError, asyncio.TimeoutError) as e:
                print("sleep watch:", e, file=sys.stderr, flush=True)
                if lock is not None:
                    os.close(lock)
                    lock = None
                if self.system:
                    self.system.close()
                await asyncio.sleep(30)

    async def woke(self, window):
        if not window:
            return
        self.standby = window
        line = json.dumps(window)
        path = self.state + "/sleeps.jsonl"
        try:
            old = open(path).read().splitlines()[-199:]
        except OSError:
            old = []
        # A longer session replaces the shorter one it grew out of.
        old = [x for x in old if json.loads(x).get("start") != window["start"]]
        with open(path + ".new", "w") as f:
            f.write("\n".join(old + [line]) + "\n")
        os.replace(path + ".new", path)
        inc = detect.standby_incident(window)
        past = [json.loads(x) for x in old]
        usual = watch.worse(window, past)
        if usual is not None and self.session:
            # Only the first long sleep after a repair: what changed since the last one before it?
            gone = max(w["end"] for w in past if w["seconds"] >= 1800)
            r = after.before(window["start"], self.session.home, acting=self.mine, window=window["start"] - gone)
            if r:
                inc = detect.standby_incident(window, round(usual), usual=usual)
                inc["after"] = {**r, "text": after.words(r)}
        if inc and self.now and self.detector._ready(time.monotonic(), ("sleep", window["start"])):
            await self.file(inc, window)

    # socket --------------------------------------------------------------------
    def push(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode() + b"\n"
        for w in list(self.subscribers):
            if w.is_closing() or w.transport.get_write_buffer_size() > 1 << 20:
                self.subscribers.discard(w)  # it stopped listening
            else:
                w.write(data)

    def allowed(self, w):
        pid, uid, gid = struct.unpack("3i", w.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return uid in (0, os.geteuid()) or bool(self.session and uid == self.session.uid)

    async def client(self, r, w):
        try:
            if not self.allowed(w):
                return
            while line := await r.readline():
                try:
                    q = json.loads(line)
                    out = {"id": q.get("id"), "result": await self.answer(q["method"], q.get("params") or {}, w)}
                except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
                    out = {"id": q.get("id") if isinstance(q, dict) else None, "error": str(e) or type(e).__name__}
                w.write(json.dumps(out, separators=(",", ":")).encode() + b"\n")
                await w.drain()
        except (ConnectionError, ValueError, UnboundLocalError):
            pass
        finally:
            self.subscribers.discard(w)
            w.close()

    async def answer(self, method, p, w=None):
        if method not in METHODS:
            raise ValueError("unknown method")
        if self.stale and method in ("get_snapshot", "get_processes", "generate_report", "close_case"):
            self.procs.sweep(time.monotonic(), detail=0.0)
            self.stale = False
        if method == "get_snapshot":
            return self.snapshot()
        if method == "get_brief_line":
            return self.brief_line()
        if method == "get_processes":
            return self.procs.listing(str(p.get("sort", "impact")), str(p.get("query", "")), max(1, min(1000, int(p.get("limit", 500)))))
        if method == "get_battery_history":
            t = time.monotonic()
            try:
                sleeps = [json.loads(x) for x in open(self.state + "/sleeps.jsonl").read().splitlines()[-20:]]
            except (OSError, ValueError):
                sleeps = []
            return {"points": [[round((x - t) / 60, 1), ma, cap] for x, ma, cap in self.battery.history], "sleeps": sleeps, "charges": self.charger.past}
        if method == "get_usage":
            return self.usage.view(max(1, min(7, int(p.get("days", 1)))), self.battery.last.get("full_mah"))
        if method == "subscribe":
            self.subscribers.add(w)
            self.wake.set()
            return True
        if method == "unsubscribe":
            self.subscribers.discard(w)
            return True
        if method == "calibrate_baseline":
            return await self.calibrate(max(5, min(300, int(p.get("seconds", 60)))))
        if method == "throttle_target":
            return self.throttle.apply(int(p["pid"]), int(p.get("start") or 0), time.monotonic())
        if method == "unthrottle_target":
            return self.throttle.undo(int(p["pid"]))
        if method == "set_fine":
            name = str(p.get("name") or "")[:100]
            if name:
                (self.unused.fine.discard if p.get("fine") is False else self.unused.fine.add)(name)
                with open(self.state + "/fine.json.new", "w") as f:
                    json.dump(sorted(self.unused.fine), f)
                os.replace(self.state + "/fine.json.new", self.state + "/fine.json")
            return sorted(self.unused.fine)
        if method == "generate_report":
            return await self.file(self.manual(p.get("key")), self.standby, tell=False)
        if method == "list_reports":
            return self.store().index(int(p.get("limit", 30)), bool(p.get("closed")))
        if method == "get_repair":
            if not self.session:
                return None
            n = int(p["case"])
            with self.mine():
                own = repair.read(repair.own(self.session.home, n, "perfguard"))
            return repair.summary(own, [m for m in map(repair.read, repair.steps(f"p{n}")) if m], self.session.home)
        store = self.store()
        n = p.get("case") or store.latest()
        r = store.read(int(n))
        if not r:
            raise ValueError("no such report" if p.get("case") else "no open case")
        if method == "close_case":
            # An agent's word is checked against the measurements. The owner may close anything.
            why = None if p.get("force") else self.still(r)
            if why:
                raise ValueError("not closed, the problem is still there: " + why)
            note = "".join(c for c in str(p.get("note") or "") if c.isprintable())[:300]
            store.finish(r["case"], note)
            (self.open or {}).pop(r["case"], None)
            self.forget(r)
            print(f"case {r['case']}: done", flush=True)
            if self.session:
                await self.session.dismiss(r["case"])
            self.push({"event": "done", "case": r["case"], "note": note})
            return {"case": r["case"], "note": note}
        r["prompt"] = prompt.build(r)  # older cases get today's question too
        if method == "get_report":
            return self.undoable(r)
        # The daemon has no network. It hands out the checked text; `perfguard dispatch` sends it as the user.
        print(f"case {r['case']}: prompt handed out for sending", flush=True)
        return {"case": r["case"], "prompt": r["prompt"]}

    def forget(self, r):
        if r["rule"] == "after":
            self.watch.over(report.about(r) or "heat")
        if self.session:
            self.session.undo.pop(r["case"], None)

    async def settle(self, t):
        """Close what is over, but not what keeps coming back."""
        store = self.store()
        if self.open is None:
            self.open = {}
            for n in store.numbers()[-60:]:
                r = None if store.done(n) else store.read(n)
                if r:
                    self.open[n] = [r["rule"], report.about(r), r["title"], None]
        active = {r.key for r in self.detector.rules if r.active}
        known = {r.key for r in self.detector.rules} | {"wakeups", "smooth", "after"}
        for n, c in list(self.open.items()):
            rule, key, title, calm = c
            if rule not in known:  # asked for by hand, or a finished night: for the owner to judge
                del self.open[n]
            elif rule in active or (rule == "wakeups" and key in self.detector.waking) or (rule == "smooth" and not self.smooth.proved(key)) \
                    or (rule == "after" and self.watch.still(key or "heat", self.now)):
                c[3] = None  # not scrolling at all proves nothing
            elif calm is None:
                c[3] = t
            elif t - calm >= CALM:
                del self.open[n]
                if self.returns(store, rule, key) >= 2:
                    continue  # the third time in a day is no accident
                store.finish(n, ALONE)
                self.forget({"case": n, "rule": rule, "culprit": {"key": key}})
                print(f"case {n}: went away by itself", flush=True)
                if self.session:
                    try:
                        await self.session.over(n, title)
                    except (OSError, RuntimeError, asyncio.TimeoutError):
                        pass
                self.push({"event": "done", "case": n, "note": ALONE})

    def returns(self, store, rule, key):
        """How often this same problem came and went in the last day."""
        count = 0
        for n in store.numbers()[-60:]:
            done = store.done(n)
            if done and done["note"] == ALONE and time.time() - time.mktime(time.strptime(done["time"][:19], "%Y-%m-%d %H:%M:%S")) < 86400:
                r = store.read(n)
                count += bool(r) and r["rule"] == rule and report.about(r) == key
        return count

    def still(self, r):
        """Why a case is not over yet, or None."""
        self.snapshot()  # brings the groups up to date
        for rule in self.detector.rules:
            if rule.key == r["rule"] and rule.active:
                return rule.title.lower()
        key = (r["culprit"] or {}).get("key")
        if r["rule"] == "wakeups" and key in self.detector.waking and self.detector.waking[key] is None:
            return r["title"].lower()
        if r["rule"] == "smooth" and self.smooth.verdict(time.monotonic(), report.about(r)):
            return r["title"].lower() + ", just now"
        if r["rule"] == "after" and self.watch.still(key or "heat", self.now):
            return r["title"].lower()
        g = next((x for x in self.now["groups"] if x["key"] == key), None)
        if r["rule"] == "manual" and r["unit"] == "impact" and g and g["impact"] >= r["limit"]:
            return f"{g['name']} still weighs {g['impact']:g}, limit {r['limit']}"
        return None

    def manual(self, key):
        """A report on request: about the chosen target, or about the whole phone."""
        self.snapshot()  # brings the groups up to date
        groups, s = self.now["groups"], self.now["score"]
        g = next((x for x in groups if x["key"] == key), None)
        if key and not g:
            raise ValueError("that target is gone")
        if g:
            return detect.incident("PERF_SLOWDOWN", "manual", "Report on " + g["name"], g["impact"], detect_high(), "impact", 0, g)
        return detect.incident("PERF_SLOWDOWN", "manual", "Report on the whole phone", s["score"], 80, "/100", 0, detect.culprit(groups, "impact"))

    async def calibrate(self, seconds):
        if self.calibrating is not None:
            raise ValueError("already calibrating")
        self.calibrating = []
        try:
            end = time.monotonic() + seconds
            while time.monotonic() < end or len(self.calibrating) < 5:
                await asyncio.sleep(1)
                self.wake.set()
            return {"idle": self.baseline.calibrate(self.calibrating, time.strftime("%Y-%m-%d %H:%M")), "samples": len(self.calibrating)}
        finally:
            self.calibrating = None

    # the loop --------------------------------------------------------------------
    async def find_session(self, t):
        if t - self.last["session"] < 30:
            return
        self.last["session"] = t
        who = session.find()
        if who and (not self.session or self.session.uid != who[0]):
            self.session = session.Session(*who)
            self.open = None
        elif not who and self.session:
            self.session.close()
            self.session = None
        self.guard = guard(self.fs)

    def publish(self):
        """One line for the home screen, rewritten only when it changes."""
        line = self.brief_line()
        quiet = re.sub(r" \u00b7 \d+ mA$", "", line)
        if quiet != self.brief:
            self.brief = quiet
            try:
                with open(os.path.dirname(SOCKET) + "/brief", "w") as f:
                    f.write(quiet + "\n")
            except OSError:
                pass

    async def loop(self):
        while True:
            t = time.monotonic()
            try:
                await self.find_session(t)
                for inc in self.measure(t):
                    await self.file(inc)
                if self.hint and self.session:
                    text, self.hint = self.hint, None
                    print("charger:", text, flush=True)
                    await self.session.notify(0, "Charging slowly", text, False)
                if t - self.last["settle"] >= 30 and self.session:
                    self.last["settle"] = t
                    self.look_for_repair(t)
                    await self.settle(t)
                if self.session and t - self.last["screen"] >= (10 if self.watched() else 60):
                    self.last["screen"] = t
                    self.screen_info = await self.session.screen() if self.now["soc"]["screen"] else {**self.screen_info, "app": None}
                    self.windows = self.screen_info.pop("windows", self.windows)
                    self.front = self.screen_info.pop("front", None)  # a dark screen shows nothing
                self.publish()
                if self.watched():
                    self.push({"event": "snapshot", "data": self.snapshot()})
            except Exception as e:  # one bad reading must not end the watch
                import traceback
                traceback.print_exc()
                print("tick failed:", e, file=sys.stderr, flush=True)
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), max(0.2, self.interval(t) - (time.monotonic() - t)))
            except asyncio.TimeoutError:
                pass

    async def run(self, path=SOCKET):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        server = await asyncio.start_unix_server(self.client, path, limit=65536)
        os.chmod(path, 0o666)  # who may talk is decided by user, in allowed()
        stop = asyncio.Event()
        for s in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(s, stop.set)
        tasks = [asyncio.create_task(self.loop())]
        if os.geteuid() == 0:
            tasks.append(asyncio.create_task(self.watch_sleep()))
            tasks.append(asyncio.create_task(self.watch_touch()))
        gc.collect()
        gc.freeze()
        await stop.wait()
        for task in tasks:
            task.cancel()
        self.throttle.expire(0, everything=True)
        self.usage.save(0, now=True)
        server.close()


def detect_high():
    from .procs import HIGH
    return HIGH


def main():
    os.umask(0o022)
    asyncio.run(Daemon().run())


if __name__ == "__main__":
    main()
