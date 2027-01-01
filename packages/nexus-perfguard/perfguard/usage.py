# SPDX-License-Identifier: MIT
"""What used the battery, by day. The total is measured. The share of each app is an estimate from
its processor and graphics time, and never more than that work can cost: the rest is the screen's."""
import json
import os
import time

KEEP = 8  # days
CPU_MA, GPU_MA = 3.1, 4.0  # at most, for each 1 % of one core or of the GPU
SCREEN, DARK, SLEEP, SYSTEM = "+screen", "+dark", "+sleep", "+system"
LABELS = {SCREEN: "Screen and the phone itself", DARK: "Awake with a dark screen", SLEEP: "Asleep", SYSTEM: "System programs"}


def today():
    return time.strftime("%Y-%m-%d")


class Usage:
    def __init__(self, path, hz=100):
        self.path, self.hz = path, hz
        self.seen, self.at, self.boot, self.saved = None, None, 0.0, 0.0
        self.ma, self.dirty = [], False
        try:
            with open(path) as f:
                days = json.load(f)
            self.days = {d: {"s": float(v["s"]), "use": {str(k): float(x) for k, x in v["use"].items()}} for d, v in days.items()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            self.days = {}

    def add(self, name, mah, seconds=0.0):
        d = self.days.setdefault(today(), {"s": 0.0, "use": {}})
        d["s"] += seconds
        if mah > 0:
            d["use"][name] = d["use"].get(name, 0.0) + mah
        self.dirty = True
        for old in sorted(self.days)[:-KEEP]:
            del self.days[old]

    def note(self, bat):
        """Every battery reading. One on the cable ends the stretch."""
        if bat.get("discharging") and bat.get("ma"):
            self.ma.append(bat["ma"])
        else:
            self.ma, self.seen = [], None

    def step(self, t, boot, table, group, screen, floor):
        """t: seconds awake. group(p) -> (name, is system). floor: mA this phone needs with nothing running."""
        now = {pid: (p.start, p.ticks, p.gpu_prev or 0) for pid, p in table.items()}
        if self.seen is not None and self.ma and t > self.at:
            dt, ma, raw = t - self.at, sum(self.ma) / len(self.ma), {}
            for pid, (start, ticks, gpu) in now.items():
                old = self.seen.get(pid)
                if old is None or old[0] != start:
                    if start / self.hz < self.boot:
                        continue  # it ran before, but was not seen: nobody knows when it worked
                    old = (start, 0, 0)
                cpu, gfx = 100 * (ticks - old[1]) / self.hz / dt, (gpu - old[2]) / 1e7 / dt
                if cpu > 0 or gfx > 0:
                    name, system = group(table[pid])
                    name = SYSTEM if system else name
                    raw[name] = raw.get(name, 0.0) + CPU_MA * max(0.0, cpu) + GPU_MA * max(0.0, min(100.0, gfx))
            total = sum(raw.values())
            part = min(1.0, max(0.0, ma - floor) / total) if total else 0.0
            for name, x in raw.items():
                self.add(name, x * part * dt / 3600)
            self.add(SCREEN if screen else DARK, (ma - total * part) * dt / 3600, dt)
        self.seen, self.at, self.boot, self.ma = now, t, boot, self.ma[-1:]

    def slept(self, a, b):
        """Two looks at the battery, before and after a sleep."""
        if a and a["discharging"] and b["discharging"] and a["charge"] and b["charge"]:
            self.add(SLEEP, a["charge"] - b["charge"], b["boot"] - a["boot"])

    def save(self, t, now=False):
        if self.dirty and (now or t - self.saved >= 300):
            with open(self.path + ".new", "w") as f:
                json.dump({d: {"s": round(v["s"]), "use": {k: round(x, 3) for k, x in v["use"].items()}} for d, v in self.days.items()}, f)
            os.replace(self.path + ".new", self.path)
            self.saved, self.dirty = t, False

    def view(self, days, full_mah, limit=12):
        first = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400 * (days - 1)))
        use, seconds = {}, 0.0
        for d, v in self.days.items():
            if d >= first:
                seconds += v["s"]
                for k, x in v["use"].items():
                    use[k] = use.get(k, 0.0) + x
        pct = lambda x: round(100 * x / (full_mah or 5000), 1)
        rows = [{"name": LABELS.get(k, k), "app": k not in LABELS, "mah": round(x, 1), "pct": pct(x)} for k, x in sorted(use.items(), key=lambda i: -i[1])]
        rest = sum(r["mah"] for r in rows[limit:])
        total = sum(use.values())
        return {"days": days, "seconds": round(seconds), "mah": round(total), "pct": pct(total), "rows": rows[:limit]
                + ([{"name": f"{len(rows) - limit} others", "app": False, "mah": round(rest, 1), "pct": pct(rest)}] if rest else [])}
