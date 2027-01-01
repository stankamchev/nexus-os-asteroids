# SPDX-License-Identifier: MIT
"""faultguardd: waits for faults, files them and tells the owner. It has no network and changes nothing on the phone."""
import asyncio
import gc
import json
import os
import re
import signal
import socket
import struct
import sys
import time
from collections import OrderedDict

from perfguard import redact, session
from perfguard.dbus import Bus
from perfguard.fs import Fs
from perfguard.report import acting_as
from perfguard.soc import guard

from . import __version__, SOCKET, evidence, journal, prompt, repair, sort
from .cases import DAY, Cases, rate
from .desk import SD, Desk, services, unit_state
from .learn import Rules

STATE = "/var/lib/faultguard"
CALM = 1800       # a service that runs again for this long is fine
FRESH = 600       # older faults are filed without ringing
LOOP, LOOP_S = 5, 60  # this often in this time is a crash loop
ALONE = "It went away by itself."
QUIET = "It has not happened again for a day."
METHODS = ("get_snapshot", "list_cases", "get_case", "get_prompt", "close_case", "set_harmless", "repair_changed", "get_rules", "forget_rule", "set_auto", "looked", "get_inventory", "run_audit", "get_brief_line", "subscribe", "unsubscribe")


class Daemon:
    def __init__(self, fs=None, state=STATE):
        self.fs, self.state = fs or Fs(), state
        self.desk = self.cases = self.system = self.rules = None
        self.run_cmd = evidence.output
        self.subscribers = set()
        self.cursor = self.saved = None
        self.saved_at = 0.0
        self.murmur = OrderedDict()  # kernel complaints that are no faults: text -> [count, last]
        self.pacnew, self.audited, self.auditing = [], None, asyncio.Lock()
        self.guard = guard(self.fs)
        self.started = time.time()
        self.brief = None
        self.pause = 1.5
        self.home, self.undo_root = "/home", repair.ROOT
        try:
            self.cursor = self.saved = open(state + "/cursor").read().strip() or None
        except OSError:
            pass

    # faults --------------------------------------------------------------------
    def owner(self):
        return self.desk.uid if self.desk else 1000

    async def entry(self, e):
        try:
            f = sort.classify(e, self.owner())
            if f:
                await self.fault(f)
                if f["code"] == "stuck" and f["name"] == "Hyprland" and (c := self.cases.open.get(f["fp"])):
                    c["told"] = False  # nobody can see it now
                    self.cases.save(c)
            elif e.get("MESSAGE") == journal.POWER and e.get("_SYSTEMD_UNIT") == "systemd-logind.service":
                await self.press(int(e.get("__REALTIME_TIMESTAMP") or 0) / 1e6)
            elif e.get("_TRANSPORT") == "kernel" and e.get("SYSLOG_FACILITY", "0") == "0" and (e.get("PRIORITY", "6") <= "3" or e.get("MESSAGE", "").startswith("WARNING: ")):
                self.hum(e)
        except Exception as x:  # one strange line must not end the watch
            print("entry failed:", repr(x), file=sys.stderr, flush=True)
        self.cursor = e.get("__CURSOR", self.cursor)
        if time.monotonic() - self.saved_at > 300:
            self.save_cursor()

    async def press(self, t):
        """Nothing moves, so somebody presses the power button: see whether the screen still answers. Costs nothing while nobody does."""
        if abs(time.time() - t) < 30 and self.system and self.system.sock:
            await self.system.call(SD, "/org/freedesktop/systemd1", SD + ".Manager", "StartUnit", "ss", (journal.STUCK, "replace"))

    async def missed(self):
        """After the restart: say what could not be said on a stuck screen."""
        up = float((self.fs.read("/proc/uptime") or "0").split()[0])
        for c in list(self.cases.open.values()):
            if c.get("told") is False and c["last"] < time.time() - up:
                c["told"] = True
                self.cases.save(c)
                await self.tell(c, c["title"], "That was before the phone was restarted. " + self.words(c), True)

    def save_cursor(self):
        self.saved_at = time.monotonic()
        if self.cursor and self.cursor != self.saved:
            with open(self.state + "/cursor.new", "w") as f:
                f.write(self.cursor)
            os.replace(self.state + "/cursor.new", self.state + "/cursor")
            self.saved = self.cursor

    def hum(self, e):
        text = re.sub(r"0x[0-9a-f]+|\b\d+\b", "N", e.get("MESSAGE", ""))[:160]
        row = self.murmur.setdefault(text, [0, 0.0])
        row[0] += 1
        row[1] = int(e.get("__REALTIME_TIMESTAMP") or 0) / 1e6
        self.murmur.move_to_end(text)
        while len(self.murmur) > 60:
            self.murmur.popitem(last=False)

    async def fault(self, f):
        if f["fp"] in self.cases.harmless:
            return
        if f.pop("more", False):  # one more line about a case that was just opened
            c = self.cases.open.get(f["fp"])
            line = (await self.redactor()).clean(f["text"])[0]
            if c and line not in c["text"] and len(c["text"]) < 20:
                c["text"].append(line)
                self.cases.save(c)
            return
        fresh = time.time() - f["t"] < FRESH
        c = self.cases.again(f)
        if c:
            # It is the same case. Only when it turns into a loop is there something new to say.
            if fresh and not c.get("loop") and rate(c, f["t"], LOOP_S) >= LOOP:
                c["loop"], c["severity"] = True, "CRIT"
                self.cases.save(c)
                await self.tell(c, f"{c['name']} keeps failing", f"{rate(c, f['t'], LOOP_S)} times within a minute. " + self.words(c), True)
            self.changed()
            return
        if fresh and f["layer"] == sort.KERNEL:
            await asyncio.sleep(self.pause)  # the kernel is still writing down where it happened
        c = self.cases.add(f)
        c["known"] = k = self.rules.known(c)
        if k and k["repeat"]:
            c["why"] += f" This happened before, on {time.strftime('%-d %B', time.localtime(k['t']))}, and the repair is known. FIX IT FOR ME shows it to you first."
        elif k and k["exact"] and k["changed"]:
            c["why"] += f" It was repaired before, in case #{k['case']:03d}, so that repair did not hold."
        elif k and k["exact"]:
            c["why"] += f" Seen before, in case #{k['case']:03d}: {k['note']}"
        c["log"], c["package"] = await asyncio.gather(evidence.log_lines(f, self.run_cmd), self.package(f))
        clean = (await self.redactor()).clean({k: c[k] for k in ("name", "title", "why", "unit", "exe", "frame", "text", "log", "package", "report")})
        c.update(clean)
        self.cases.save(c)
        print(f"case {c['case']}: {c['layer']} {c['name']} {c['code']}", flush=True)
        if fresh:
            look = not (k and k["repeat"]) and self.rules.may_look()
            await self.tell(c, c["title"], c["why"] + " The AI is looking for the cause." if look else self.words(c), c["severity"] == "CRIT")
            if look and self.desk:
                await self.desk.start("look", c["case"])
        self.changed({"event": "case", "case": c["case"]})

    async def redactor(self):
        return redact.Redactor({**redact.identifiers(self.fs), **redact.modem(await self.run_cmd("mmcli", "-m", "any", "-K"))})

    async def package(self, f):
        return None if f["android"] or not f["exe"] else await evidence.package(self.fs, f["exe"], self.run_cmd)

    async def repaired(self, c, running=False):
        """What a repair changed, from the copies made before it."""
        with acting_as(self.cases.uid, self.cases.gid):
            own = repair.read(repair.own(self.home, c["case"]))
        admin = [m for m in map(repair.read, repair.steps(c["case"], self.undo_root)) if m]
        parts = [m for m in [own, *admin] if m]
        files = [(f, m) for m in parts for f in m.get("files", [])]
        changed = [x for m in parts for x in (m["packages"] or []) if isinstance(x, list)]
        out = None
        if running or files or changed:
            states = {m["state"] for m in parts if m.get("files") or m["state"] == "open" or any(isinstance(x, list) for x in m["packages"] or [])}
            out = {"state": "running" if running or "open" in states else "done" if "done" in states else "undone", "packages": changed,
                   "files": [{"path": f["path"].replace(self.home + "/", "~/"), "what": "new" if not f["was"] else "removed" if not f["now"] else "changed", "diff": f["diff"],
                              "admin": m is not own, "undone": m["state"] == "undone"} for f, m in files][:60],
                   "admin": any(m["state"] == "done" for m in admin),
                   "failed": [x for m in parts for x in m.get("failed", [])]}
        c["repair"] = (await self.redactor()).clean(out)
        self.cases.save(c)

    async def looked(self, c, fix, text):
        """The AI had a look by itself: put what it found into the notification that is still there."""
        text = (await self.redactor()).text("".join(x for x in text if x.isprintable() or x == "\n")).strip()
        c["opinion"] = {"fix": bool(fix), "text": text if len(text) < 1500 else text[:1500].rsplit(" ", 1)[0] + "..."} if text else None
        self.cases.save(c)
        old = self.desk.shown_as(c["case"])
        if old and c["status"] == "OPEN":
            short = text if len(text) < 230 else text[:230].rsplit(" ", 1)[0] + "..."
            await self.desk.notify(c["case"], c["title"], short or self.words(c), c["severity"] == "CRIT", old)
        self.changed()
        return True

    def words(self, c):
        return c.get("why", "") + " The report is saved."

    async def tell(self, c, title, text, urgent):
        if self.desk:
            try:
                await self.desk.dismiss(c["case"])  # a changed notification neither rings nor wakes the phone, a new one does
                await self.desk.notify(c["case"], title, text, urgent)
            except (OSError, RuntimeError, asyncio.TimeoutError) as e:
                print("notification failed:", repr(e), file=sys.stderr, flush=True)

    async def close(self, c, note, aloud=True, by="itself"):
        if c.get("repair"):  # from here on, later changes are not part of it
            with acting_as(self.cases.uid, self.cases.gid):
                repair.finish(repair.own(self.home, c["case"]))
            await self.repaired(c)
        if by == "itself" and c.get("agent") and note in (ALONE, QUIET):
            note = "It stopped after the repair."
        self.cases.finish(c, note)
        mended = (c.get("repair") or {}).get("state") == "done" or c.get("commands")
        if c.get("agent") and (by == "agent" and note or by == "itself" and mended):  # when the owner closes it, nobody knows whether it helped
            self.rules.learn(c)
        print(f"case {c['case']}: done", flush=True)
        if self.desk:
            try:
                await (self.desk.over(c["case"], "Solved: " + c["title"], note) if aloud else self.desk.dismiss(c["case"]))
            except (OSError, RuntimeError, asyncio.TimeoutError):
                pass
        self.changed({"event": "done", "case": c["case"], "note": note})

    async def settle(self, now):
        """A service is over when it runs again, a crash when it stays away for a day."""
        self.rules.settle(now)
        for c in list(self.cases.open.values()):
            quiet = now - c["last"]
            if c["layer"] == sort.SYSTEMD and quiet >= CALM:
                if await self.state_of(c) != "failed":
                    await self.close(c, ALONE)
            elif quiet >= DAY and c["layer"] in (sort.COREDUMPS, sort.KERNEL) or (quiet >= DAY and c["code"] in ("qml", "load", "stuck")):
                await self.close(c, QUIET)
        self.cases.flush()

    async def state_of(self, c):
        """Of a unit, or 'failed' while nobody can tell."""
        try:
            bus = await self.desk.connect() if c["user"] else self.system
            return await unit_state(bus, c["unit"]) if bus else "failed"
        except (OSError, RuntimeError, asyncio.TimeoutError, AttributeError):
            return "failed"

    # checks that are not in the log --------------------------------------------
    async def settings(self):
        errors = await self.desk.config_errors()
        if errors:  # while an update replaces the file it is missing for a moment
            await asyncio.sleep(2 * self.pause)
            errors = await self.desk.config_errors()
        if errors is None:
            return
        f = sort.fault(sort.HYPR, "Hyprland", "config", "The screen settings have an error", "ERR", text=errors[:20], unit="",
                       why="Hyprland could not read all of its settings. What it did not understand is switched off.")
        if errors:
            await self.fault(f)
        elif c := self.cases.open.get(f["fp"]):
            await self.close(c, "The settings are fine again.")

    async def audit(self, changed=()):
        async with self.auditing:
            found = await evidence.audit(self.fs, self.run_cmd, changed)
            still = set()
            for name, code, sev, title, why, lines in found:
                f = sort.fault(sort.PACKAGES, name, code, title, sev, text=lines, why=why, unit="")
                still.add(f["fp"])
                if f["fp"] not in self.cases.open:
                    await self.fault(f)
            for c in [c for c in self.cases.open.values() if c["layer"] == sort.PACKAGES and c["fp"] not in still]:
                # Damaged files are only looked for after the package changed, or here, when a case asks for it.
                if c["code"] != "files" or not evidence.altered(await self.run_cmd("pacman", "-Qkk", c["name"], timeout=60)):
                    await self.close(c, "The check finds nothing wrong any more.")
            self.pacnew = await evidence.leftovers(self.run_cmd)
            self.audited = time.time()
        self.changed()
        return {"found": len(found), "pacnew": len(self.pacnew)}

    # answers -----------------------------------------------------------------------
    def snapshot(self):
        rows, layers = self.cases.rows(True, 200) if self.cases else [], {k: {"open": 0, "crit": 0} for k in sort.LAYERS}
        live = [r for r in rows if r["status"] == "OPEN"]
        for r in live:
            layers[r["layer"]]["open"] += 1
            layers[r["layer"]]["crit"] += r["severity"] == "CRIT"
        recent = sorted(rows, key=lambda r: (r["status"] != "OPEN", -(r["done"] or r["last"])))[:8]
        return {"version": __version__, "time": time.time(), "started": self.started, "open": len(live), "layers": layers, "stream": recent,
                "total": len(rows), "solved": len(rows) - len(live), "newest": max(live, key=lambda r: r["last"], default=None),
                "repairing": next((r["case"] for r in live if r["repair"] == "running"), 0),
                "harmless": len(self.cases.harmless) if self.cases else 0, "auto": bool(self.rules and self.rules.auto), "learned": len(self.rules.rules) if self.rules else 0, "guard": self.guard, "audited": self.audited, "brief": self.brief_line()}

    def brief_line(self):
        live = list(self.cases.open.values()) if self.cases else []
        if not live:
            return "FAULTS 0 \u2014 nothing is broken"
        c = max(live, key=lambda c: (c["severity"] == "CRIT", c["last"]))
        return f"FAULTS {len(live)} \u2014 {c['title']}" + (f" \u00d7{c['count']}" if c["count"] > 1 else "")

    async def inventory(self):
        """Everything that can break, and how it is: [layer, name, state, text]; state is BAD, NOTE or OK."""
        out = [[c["layer"], c["name"], "BAD", f"{c['title']} \u00b7 case #{c['case']:03d}" + (f" \u00b7 {c['count']} times" if c["count"] > 1 else "")] for c in self.cases.open.values()]
        bad = {(r[0], r[1]) for r in out}
        for text, (n, last) in sorted(self.murmur.items(), key=lambda x: -x[1][1]):
            out.append(["KERNEL", "driver message", "NOTE", f"{n}\u00d7, harmless so far \u00b7 {text}"])
        for line in (self.fs.read("/proc/modules") or "").splitlines():
            f = line.split()
            out.append(["KERNEL", f[0], "OK" if f[4] == "Live" else "NOTE", f"{f[4].lower()}, {int(f[1]) // 1024} kB, used by {f[2]}"])
        for who, get in (("system", self.system), ("yours", self.desk and self.desk.connect)):
            try:
                bus = await get() if callable(get) else get
                for name, active, sub, text in (await services(bus) if bus else []):
                    name = sort.steady(name)
                    if active == "failed" and ("SYSTEMD", name) not in bad:
                        out.append(["SYSTEMD", name, "NOTE", f"failed earlier \u00b7 {text}"])
                    elif active == "active":
                        out.append(["SYSTEMD", name, "OK", f"{sub}, {who}"])
            except (OSError, RuntimeError, asyncio.TimeoutError):
                out.append(["SYSTEMD", "-", "NOTE", f"services ({who}) did not answer"])
        errors = await self.desk.config_errors() if self.desk else None
        if not errors:
            out.append(["HYPR", "hyprland.lua", "OK" if errors == [] else "NOTE", "settings read without errors" if errors == [] else "Hyprland did not answer"])
        ice = self.fs.read("/sys/fs/cgroup/lxc.payload.waydroid/cgroup.events")
        out.append(["COREDUMPS", "Waydroid", "OK", "not running" if ice is None else "asleep" if "frozen 1" in ice else "running"])
        out += [["PACKAGES", os.path.basename(x), "NOTE", "new default settings lie beside yours"] for x in self.pacnew]
        if not any(r[0] == "PACKAGES" and r[2] == "BAD" for r in out):
            out.append(["PACKAGES", "core programs", "OK", "all libraries found" if self.audited else "not checked yet"])
        order = {"BAD": 0, "NOTE": 1, "OK": 2}
        return sorted(out, key=lambda r: (order[r[2]], r[0], r[1].lower()))

    def push(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode() + b"\n"
        for w in list(self.subscribers):
            if w.is_closing() or w.transport.get_write_buffer_size() > 1 << 20:
                self.subscribers.discard(w)
            else:
                w.write(data)

    def changed(self, event=None):
        line = self.brief_line()
        if line != self.brief:
            self.brief = line
            try:
                with open(os.path.dirname(SOCKET) + "/brief", "w") as f:
                    f.write(line + "\n")
            except OSError:
                pass
        if self.subscribers:
            self.push({"event": "snapshot", "data": self.snapshot()})
            if event:
                self.push(event)

    def allowed(self, w):
        _, uid, _ = struct.unpack("3i", w.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return uid in (0, os.geteuid()) or bool(self.desk and uid == self.desk.uid)

    async def client(self, r, w):
        try:
            if not self.allowed(w):
                return
            while line := await r.readline():
                q = None
                try:
                    q = json.loads(line)
                    out = {"id": q.get("id"), "result": await self.answer(q["method"], q.get("params") or {}, w)}
                except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
                    out = {"id": q.get("id") if isinstance(q, dict) else None, "error": str(e) or type(e).__name__}
                w.write(json.dumps(out, separators=(",", ":")).encode() + b"\n")
                await w.drain()
        except (ConnectionError, ValueError):
            pass
        finally:
            self.subscribers.discard(w)
            w.close()

    async def answer(self, method, p, w=None):
        if method not in METHODS:
            raise ValueError("unknown method")
        if method == "subscribe":
            self.subscribers.add(w)
            return True
        if method == "unsubscribe":
            self.subscribers.discard(w)
            return True
        if not self.cases:
            raise ValueError("nobody has signed in yet")
        if method == "get_snapshot":
            return self.snapshot()
        if method == "get_brief_line":
            return self.brief_line()
        if method == "list_cases":
            return self.cases.rows(bool(p.get("closed")), max(1, min(200, int(p.get("limit", 60)))))
        if method == "get_rules":
            return self.rules.rows()
        if method == "forget_rule":
            return self.rules.forget(str(p["fp"]))
        if method == "set_auto":
            self.rules.auto = p.get("on") is True
            self.rules.save()
            self.changed()
            return self.rules.auto
        if method == "get_inventory":
            return await self.inventory()
        if method == "run_audit":
            changed = evidence.last_transaction(evidence.pacman_log(self.fs)) if p.get("update") else ()
            if p.get("later"):  # an update must not wait for it
                self.job = asyncio.create_task(self.audit(changed))
                return True
            return await self.audit(changed)
        if method == "set_harmless" and p.get("on") is False:
            self.cases.set_harmless(str(p["fp"]), "", False)
            return True
        n = int(p.get("case") or 0) or max((c["case"] for c in self.cases.open.values()), default=0)
        c = self.cases.all.get(n)
        if not c:
            raise ValueError("no such case" if p.get("case") else "no open case")
        if method == "get_case":
            return c
        if method == "get_prompt":
            return {"case": n, "prompt": prompt.build(c, p.get("task", True)), "report": c["report"], "status": c["status"]}
        if method == "looked":
            return await self.looked(c, p.get("fix"), str(p.get("text") or ""))
        if method == "repair_changed":
            if p.get("running"):
                c["agent"] = True
            if p.get("command"):
                c["commands"] = (c.get("commands") or [])[-9:] + [(await self.redactor()).text(str(p["command"])[:2000])]
            await self.repaired(c, bool(p.get("running")))
            if (c["repair"] or {}).get("state") == "undone":
                self.rules.forget(c["fp"], c["case"])
            self.changed()
            return c["repair"]
        if method == "set_harmless":
            self.cases.set_harmless(c["fp"], c["title"])
            if c["status"] == "OPEN":
                await self.close(c, "Marked as harmless. It will not be reported again.", False, "owner")
            return True
        # close_case. An agent's word is checked, the owner may close anything.
        if c["status"] != "OPEN":
            raise ValueError("that case is done already")
        if not p.get("force"):
            if c["layer"] == sort.SYSTEMD and await self.state_of(c) == "failed":
                raise ValueError("not closed, the service is still down")
            if c["code"] == "config" and await self.desk.config_errors():
                raise ValueError("not closed, Hyprland still finds errors in its settings")
            if c["layer"] == sort.PACKAGES:
                await self.audit()
                if c["status"] == "OPEN":
                    raise ValueError("not closed, the check still finds the fault")
                return {"case": n, "note": c["note"]}
            if time.time() - c["last"] < 60:
                raise ValueError("not closed, it happened less than a minute ago")
        note = "".join(x for x in str(p.get("note") or "") if x.isprintable())[:300]
        await self.close(c, (await self.redactor()).text(note), False, "owner" if p.get("force") else "agent")
        return {"case": n, "note": note}

    # the watch -----------------------------------------------------------------------
    def sign_in(self, who):
        uid, gid, home = who
        self.desk, self.home = Desk(uid, gid, home), home
        self.cases = Cases(home + "/.local/state/faultguard/incidents", home + "/Documents/FaultGuard/reports", uid, gid)
        self.learning()

    def learning(self):
        self.rules = Rules(self.cases, self.home, self.undo_root)
        self.cases.needed = self.rules.used

    async def watch_log(self):
        while True:
            t = time.monotonic()
            await journal.follow(self.cursor, self.entry)
            if time.monotonic() - t < 5:
                self.cursor = None if self.cursor == self.saved else self.saved  # a place that no longer exists
            await asyncio.sleep(5)

    async def watch_settings(self):
        while True:
            try:
                await self.desk.reloads(self.settings)
            except (OSError, ValueError, asyncio.TimeoutError):
                pass
            await asyncio.sleep(60)

    async def housekeeping(self):
        await asyncio.sleep(20)
        while True:
            try:
                if not self.system or not self.system.sock:
                    self.system = await Bus("/run/dbus/system_bus_socket", lambda m, b: None).connect()
                if not self.audited:
                    await self.audit()
                await self.missed()
                await self.settle(time.time())
            except Exception as e:
                print("housekeeping:", repr(e), file=sys.stderr, flush=True)
            await asyncio.sleep(600)

    async def work(self):
        while not (who := session.find()):  # the cases live in the owner's home
            await asyncio.sleep(10)
        self.sign_in(who)
        self.changed()
        gc.collect()
        gc.freeze()
        await asyncio.gather(self.watch_log(), self.watch_settings(), self.housekeeping())

    async def serve(self, path=SOCKET):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        server = await asyncio.start_unix_server(self.client, path, limit=65536)
        os.chmod(path, 0o666)  # who may talk is decided by user, in allowed()
        return server

    async def run(self):
        server, stop = await self.serve(), asyncio.Event()
        for s in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(s, stop.set)
        work = asyncio.create_task(self.work())
        work.add_done_callback(lambda t: stop.set())
        await stop.wait()
        failed = work.done() and not work.cancelled() and work.exception()
        work.cancel()
        await asyncio.gather(work, return_exceptions=True)
        if self.cases:
            self.cases.flush()
            self.save_cursor()
        server.close()
        if failed:
            raise failed


def main():
    os.umask(0o022)
    asyncio.run(Daemon().run())
