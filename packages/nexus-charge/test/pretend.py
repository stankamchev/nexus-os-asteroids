# SPDX-License-Identifier: MIT
"""A made-up phone: files as in /sys, the driver's own arithmetic, a charger that may misbehave, and time that flies."""
import builtins
import json
import os
from datetime import datetime

from nexuscharge import daemon, decide

BAT, USB, WLS = ("sys/class/power_supply/qcom-battmgr-" + x for x in ("bat", "usb", "wls"))


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


class Phone:
    def __init__(self, root, monkeypatch):
        self.root, self.wall, self.boot = root, at("2027-03-02 22:00"), 50000.0
        self.percent, self.hours, self.temp, self.cycle, self.plugged = 50.0, 2.0, 28.0, 40, True
        self.kind = "good"       # "latch": starts again only after a replug, "deaf": ignores the limit
        self.forgets = False     # the firmware always says 50 and 100, and somebody reads that between two writes
        self.fw = self.info = (50, 100)
        self.running, self.latched, self.sent, self.goals, self.log = True, False, [], [], []
        for d, t in (BAT, "Battery"), (USB, "USB"), (WLS, "Wireless"):
            (root / d).mkdir(parents=True)
            (root / d / "type").write_text(t + "\n")
        for d in "var/lib/nexus-charge", "run/nexus-charge", "run/nexus-alarm":
            (root / d).mkdir(parents=True)
        monkeypatch.setattr(daemon, "open", self.open, raising=False)
        self.show()
        self.d = daemon.Daemon(str(root))

    # the driver -------------------------------------------------------------
    def open(self, path, mode="r", **kw):
        if not (mode == "w" and isinstance(path, str) and path.endswith("_threshold")):
            return builtins.open(path, mode, **kw)
        phone = self

        class File:
            __enter__ = lambda s: s
            __exit__ = lambda s, *a: None
            write = lambda s, text: phone.store("start" if path.endswith("start_threshold") else "end", int(text))
        return File()

    def store(self, name, n):
        """As in qcom_battmgr.c."""
        if self.forgets:
            self.info = (50, 100)
        start, end = self.info
        if name == "start":
            n = min(95, max(50, n))
            end, delta = (min(n + 5, 100), min(5, min(n + 5, 100) - n)) if n > end else (end, end - n)
            self.info = (n, end)
        else:
            end = min(100, max(55, n))
            delta = end - start if start and end > start else 5
            self.info = (end - delta, end)
        self.sent.append((name, n))
        self.fw = (end - delta, end)

    # nature -----------------------------------------------------------------
    def show(self):
        put = lambda d, **kw: [(self.root / d / k).write_text(f"{v}\n") for k, v in kw.items()]
        put(BAT, capacity=int(self.percent), status=self.status(), current_now=int(self.amps() * 1e6), temp=int(self.temp * 10),
            cycle_count=self.cycle, charge_control_start_threshold=self.fw[0], charge_control_end_threshold=self.fw[1])
        put(USB, online=int(self.plugged)), put(WLS, online=0)

    def amps(self):
        """hours: how long this charger takes from 80 to 100%. Slower towards the end, as every battery."""
        if not self.plugged:
            return -0.3
        if not self.running:
            return -0.0045
        slow = 1.0 if self.percent < 90 else 0.6 if self.percent < 96 else 0.4
        return 5.0 * 0.2 / self.hours * 1.4 * slow

    def status(self):
        return "Discharging" if not self.plugged else "Charging" if self.running else "Full"

    def minute(self):
        start, end = self.fw
        if self.kind == "deaf":
            start, end = 95, 100
        if self.percent >= end:
            self.running, self.latched = False, True
        elif self.percent < start and not (self.kind == "latch" and self.latched) or not self.latched:
            self.running = True
            self.latched = False
        self.percent = min(100.0, max(0.0, self.percent + self.amps() / 5.0 * 100 / 60))

    def cable(self, on):
        if on and not self.plugged:
            self.latched, self.running = False, True
        self.plugged = on
        self.show()

    # time -------------------------------------------------------------------
    def look(self, **kw):
        self.show()
        r = self.d.look(wall=self.wall, boot=self.boot, **kw)
        if self.d.mem["goal"] and (not self.goals or self.goals[-1] != self.d.mem["goal"]):
            self.goals.append(self.d.mem["goal"])
        return r

    def until(self, text, asleep=True):
        """Lets the time pass. Asleep it is looked only when the percentage or the charging changes, or on a wake-up."""
        end, seen = at(text), None
        while self.wall < end:
            now = (int(self.percent), self.status(), self.plugged)
            if self.plugged and (not asleep or now != seen or self.d.wake and self.wall >= self.d.wake):
                self.look()
                self.log.append((datetime.fromtimestamp(self.wall).strftime("%H:%M"), self.percent, self.state["goal"], self.state["why"]))
            seen = now
            self.minute()
            self.wall += 60
            self.boot += 60
        self.look() if self.plugged else self.look(final=True)
        return self

    def alarm(self, text):
        (self.root / "run/nexus-alarm/next.json").write_text(json.dumps({"alarm": text and at(text), "any": None}))

    def order(self, *words):
        plugged = self.look()
        wrong = decide.order(self.d.mem, list(words), plugged)
        self.look()
        return wrong

    def restart(self):
        self.d = daemon.Daemon(str(self.root))

    def unplugged(self, minutes, drain=0):
        self.cable(False)
        self.look(), self.look(final=True)
        self.wall += minutes * 60
        self.boot += minutes * 60
        self.percent -= drain
        self.cable(True)
        self.restart()  # the program ended in between

    @property
    def state(self):
        return json.loads((self.root / "run/nexus-charge/state.json").read_text())

    def first(self, goal):
        """The time of the first look with this goal."""
        return next(t for t, _, g, _ in self.log if g == goal)
