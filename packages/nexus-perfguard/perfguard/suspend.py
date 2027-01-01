# SPDX-License-Identifier: MIT
"""What a sleep cost and what disturbed it."""
import time

TICKS = 19.2e6  # the always-on counter behind qcom_stats
STATS = ("apss", "adsp", "adsp_island", "modem", "wpss", "cxsd", "ddr")
MIN_WINDOW = 300  # shorter sleeps say nothing about drain
JOIN_GAP = 90  # the phone wakes briefly and sleeps on: still one night


def parse_stats(text):
    out = {}
    for line in (text or "").splitlines():
        k, _, v = line.partition(":")
        if v.strip().isdigit():
            out[k.strip()] = int(v)
    return out


def parse_irqs(text):
    """name -> total count over all cores"""
    lines = (text or "").splitlines()
    cores = len(lines[0].split()) if lines else 0
    out = {}
    for line in lines[1:]:
        irq, _, rest = line.partition(":")
        f = rest.split()
        counts = [int(x) for x in f[:cores] if x.isdigit()]
        label = f[-1] if len(f) > cores else irq.strip()
        key = f"{label} ({irq.strip()})"
        out[key] = out.get(key, 0) + sum(counts)
    return out


def parse_wakeups(text):
    """name -> (events, total ms awake)"""
    out = {}
    for line in (text or "").splitlines()[1:]:
        f = line.rsplit(None, 9)
        if len(f) == 10:
            n, ms = out.get(f[0], (0, 0))
            out[f[0]] = (n + int(f[2]), ms + int(f[6]))
    return out


def snapshot(fs, battery):
    b = battery.sample(time.monotonic(), "sleep")
    stats = {}
    for s in STATS:
        p = parse_stats(fs.read("/sys/kernel/debug/qcom_stats/" + s))
        if p:
            stats[s] = (p.get("Count", 0), p.get("Accumulated Duration", 0))
    return {
        "wall": time.time(), "boot": time.clock_gettime(time.CLOCK_BOOTTIME), "mono": time.monotonic(),
        "charge": battery.charge() if battery.dir else None, "capacity": b.get("capacity"),
        "volts": b.get("volts"), "discharging": b.get("discharging", False), "full": b.get("full_mah"),
        "stats": stats, "irqs": parse_irqs(fs.read("/proc/interrupts")),
        "wakeups": parse_wakeups(fs.read("/sys/kernel/debug/wakeup_sources")),
    }


def analyse(a, b):
    """Compare the moment before a sleep with the moment after it."""
    span = b["boot"] - a["boot"]
    hours = span / 3600
    out = {"start": a["wall"], "end": b["wall"], "seconds": round(span),
           "asleep": round(max(0.0, span - (b["mono"] - a["mono"]))),
           "discharging": a["discharging"] and b["discharging"], "ma": None, "mw": None, "pct_hr": None, "error_ma": None}
    if out["discharging"] and a["charge"] and b["charge"] and hours > 0:
        used = max(0.0, a["charge"] - b["charge"])
        # The counter moves in steps, so a short sleep has a wide margin.
        step = 10 if a["charge"] % 10 == 0 and b["charge"] % 10 == 0 else 1
        out["ma"] = round(used / hours, 1)
        out["error_ma"] = round(step / hours, 1)
        volts = ((a["volts"] or 3.85) + (b["volts"] or 3.85)) / 2
        out["mw"] = round(out["ma"] * volts)
        out["pct_hr"] = round(100 * out["ma"] / (b["full"] or 5000), 2)
    res = {}
    for name, (count, ticks) in b["stats"].items():
        c0, t0 = a["stats"].get(name, (count, ticks))
        res[name] = {"entries": max(0, count - c0),
                     "pct": round(min(100.0, 100 * max(0, ticks - t0) / TICKS / span), 1) if span > 0 else 0.0}
    out["residency"] = res
    irqs = {k: v - a["irqs"].get(k, 0) for k, v in b["irqs"].items()}
    out["irqs"] = sorted(([k, v] for k, v in irqs.items() if v > 0), key=lambda x: -x[1])[:8]
    wk = {k: (n - a["wakeups"].get(k, (0, 0))[0], ms - a["wakeups"].get(k, (0, 0))[1]) for k, (n, ms) in b["wakeups"].items()}
    out["wakeups"] = sorted(([k, n, ms] for k, (n, ms) in wk.items() if n > 0), key=lambda x: -x[1])[:8]
    return out


class SleepTracker:
    """Joins sleeps that follow each other closely into one standby session."""

    def __init__(self):
        self.first = self.before = None
        self.ended = None
        self.slept = 0.0

    def sleep(self, snap):
        if self.first is None or self.ended is None or snap["boot"] - self.ended > JOIN_GAP:
            self.first, self.slept = snap, 0.0
        self.before = snap

    def wake(self, snap):
        """The whole session so far, or None while it is too short to judge."""
        if self.before is None:
            return None
        self.slept += max(0.0, (snap["boot"] - self.before["boot"]) - (snap["mono"] - self.before["mono"]))
        self.before, self.ended = None, snap["boot"]
        r = analyse(self.first, snap)
        r["asleep"] = round(self.slept)
        return r if r["seconds"] >= MIN_WINDOW else None
