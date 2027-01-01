# SPDX-License-Identifier: MIT
"""The first minutes after a repair: does a program work harder, or is the chip hotter, than before it?

The usual limits still hold; this looks for changes that are too small for them, and only then.
It never undoes anything: a video opened at the wrong moment looks the same."""
from collections import deque
from statistics import median

QUIET = ("idle", "standby")
STEP = 30        # seconds between two looks at how the phone usually is
MORE_CPU, CPU_S = 25, 60     # % of one core above the most it used before, for this long
MORE_HEAT, HOT, HEAT_S = 8, 42, 120
COOL = 60        # the repair itself made the chip warm
MINE = ("perfguardd.service", "faultguardd.service")


class Watch:
    def __init__(self, seconds=300):
        self.seconds = seconds
        self.past = deque(maxlen=20)  # ten minutes: (time, charging, temperature or None, {program: cpu})
        self.was = None      # the same, kept since a repair began
        self.ended = None
        self.since, self.hot = {}, {}  # hot: what was told, key -> (figure, limit)

    @property
    def on(self):
        return self.was is not None and self.ended is not None

    def turn(self, t, busy):
        """busy: somebody is repairing now."""
        if busy:
            if self.was is None:
                self.was, self.since = list(self.past), {}
            self.ended = None
        elif self.was is not None:
            if self.ended is None:
                self.ended = t
            elif t - self.ended > self.seconds:
                self.was = self.ended = None

    def note(self, t, ctx):
        if self.was is None and (not self.past or t - self.past[-1][0] >= STEP):
            quiet = ctx["profile"] in QUIET
            self.past.append((t, not ctx["battery"].get("discharging"), ctx["soc"]["temp"].get("soc") if quiet else None, {g["key"]: g["cpu"] for g in ctx["groups"]}))

    def step(self, t, ctx, windows=()):
        """New findings: [(key, figure, before, now, limit, seconds, group)]. windows: programs with a window, which the owner uses."""
        if not self.on or len(self.was) < 3:
            return []
        quiet, out, seen = ctx["profile"] in QUIET, [], set()
        for g in ctx["groups"]:
            k = g["key"]
            # While the phone is in use, only services are judged: the screen and the apps have work to do.
            if k in self.hot or g["unit"] in MINE or k in windows or not (quiet or g["service"]):
                continue
            old = max(x[3].get(k, 0) for x in self.was)
            if g["cpu"] > old + MORE_CPU and self._held(seen, k, t, CPU_S):
                out.append((k, "cpu", old, g["cpu"], old + MORE_CPU, CPU_S, g))
        temp, charging = ctx["soc"]["temp"].get("soc"), not ctx["battery"].get("discharging")
        old = [x[2] for x in self.was if x[2] is not None and x[1] == charging]
        if quiet and temp is not None and len(old) >= 3 and "heat" not in self.hot and t - self.ended >= COOL:
            limit = max(HOT, max(old) + MORE_HEAT)
            if temp > limit and self._held(seen, "heat", t, HEAT_S):
                out.append(("heat", "temp", max(old), temp, limit, HEAT_S, None))
        self.since = {k: v for k, v in self.since.items() if k in seen}
        for k, figure, _, _, limit, _, _ in out:
            self.hot[k] = figure, limit
        return out

    def _held(self, seen, k, t, seconds):
        seen.add(k)
        return t - self.since.setdefault(k, t) >= seconds

    def still(self, k, ctx):
        """Whether what was told is still so. After a restart of this program nobody knows, and that counts as no."""
        figure, limit = self.hot.get(k, (None, 0))
        if figure == "temp":
            return (ctx["soc"]["temp"].get("soc") or 0) > limit
        return figure == "cpu" and any(g["key"] == k and g["cpu"] > limit for g in ctx["groups"])

    def over(self, k):
        self.hot.pop(k, None)


def worse(window, earlier):
    """Did this sleep use clearly more than the ones before? Returns what was usual, or None."""
    fair = lambda w: w.get("discharging") and w.get("ma") is not None and w.get("seconds", 0) >= 1800
    old = [w["ma"] for w in earlier if fair(w)][-5:]
    if not fair(window) or len(old) < 2:
        return None
    usual = median(old)
    return usual if window["ma"] - window["error_ma"] > max(usual * 1.25, usual + 20) else None
