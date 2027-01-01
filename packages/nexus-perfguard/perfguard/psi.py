# SPDX-License-Identifier: MIT
"""Pressure stall information: how long work waited for CPU, memory or storage."""
KINDS = ("cpu", "memory", "io")


def parse(text):
    """{'some': {'avg10': 1.2, ..., 'total': 123}, 'full': {...}}"""
    out = {}
    for line in (text or "").splitlines():
        kind, *fields = line.split()
        out[kind] = {k: (int(v) if k == "total" else float(v)) for k, v in (f.split("=") for f in fields)}
    return out


class Psi:
    def __init__(self, fs, base="/proc/pressure/"):
        self.fs, self.base, self.prev, self.at = fs, base, {}, None

    def sample(self, now):
        """avg10/60/300 for each resource, and the share of time stalled since the last sample."""
        out, dt = {}, (now - self.at) if self.at is not None else 0
        for kind in KINDS:
            p = parse(self.fs.hot(self.base + kind))
            r = {}
            for level in ("some", "full"):
                v = p.get(level, {"avg10": 0.0, "avg60": 0.0, "avg300": 0.0, "total": 0})
                old = self.prev.get((kind, level), v["total"])
                self.prev[kind, level] = v["total"]
                live = (v["total"] - old) / (dt * 1e4) if dt > 0 else v["avg10"]
                r[level] = {**v, "live": round(max(0.0, min(100.0, live)), 2)}
            out[kind] = r
        self.at = now
        return out
