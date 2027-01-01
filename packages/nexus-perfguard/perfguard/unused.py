# SPDX-License-Identifier: MIT
"""Programs that run although nobody uses them. They are pointed out, never reported as a fault."""
import math

ASLEEP_S, ASLEEP_MB = 300, 300  # frozen for 5 min, and worth mentioning
BUSY_S, BUSY_CPU = 600, 10.0    # behind the scenes for 10 min, % of one core on average
OWN = {"perfguardd.service"}
APPS = ("wayland-wm@", "app-", "session-")


def may_stop(g):
    """Android as a whole, or an app the owner started. System services are left alone."""
    return not g["critical"] and g["name"] != "perfguard-ui" and (g["key"] == "waydroid" or g["unit"].startswith(APPS))


def span(s):
    return f"{s / 3600:.0f} h" if s >= 5400 else f"{max(1, round(s / 60))} min"


class Unused:
    def __init__(self):
        self.seen = {}
        self.at = None
        self.fine = set()  # names the owner does not want to hear about

    def step(self, t, groups, front=None, windows=None):
        """front: group key of the app in front, windows: keys of all with a window (None: unknown)."""
        first = self.at is None
        dt, self.at = 0.0 if first else t - self.at, t
        old, self.seen = self.seen, {}
        for g in groups:
            if g["critical"] or g["unit"] in OWN or g["name"] == "perfguard-ui":
                continue
            s = old.get(g["key"]) or {"cpu": 0.0, "asleep": None, "busy": None}
            s["cpu"] += (1 - math.exp(-dt / 120)) * (g["cpu"] - s["cpu"])
            s["asleep"] = (s["asleep"] if s["asleep"] is not None else t - ASLEEP_S * first) if g["asleep"] else None  # found asleep: it has been for a while
            hidden = windows is not None and g["key"] != front and s["cpu"] >= BUSY_CPU
            s["busy"] = (s["busy"] if s["busy"] is not None else t) if hidden else None
            s["window"] = bool(windows and g["key"] in windows)
            self.seen[g["key"]] = s

    def list(self, groups, uptime):
        out = []
        for g in groups:
            s = self.seen.get(g["key"])
            if not s or g["name"] in self.fine:
                continue
            ran = span(max(0, uptime - g["oldest"]))
            if s["asleep"] is not None and self.at - s["asleep"] >= ASLEEP_S and g["rss"] >= ASLEEP_MB:
                why = f"Asleep: no processor use, but it holds {g['rss'] / 1024:.1f} GB. Started {ran} ago."
            elif s["busy"] is not None and self.at - s["busy"] >= BUSY_S:
                why = (f"Works in the background: {s['cpu']:.0f}% of a core for {span(self.at - s['busy'])}, "
                       + ("its window is not in front." if s["window"] else "and it has no window."))
            else:
                continue
            out.append({"key": g["key"], "name": g["name"], "why": why, "asleep": g["asleep"], "stop": may_stop(g)})
        return out
