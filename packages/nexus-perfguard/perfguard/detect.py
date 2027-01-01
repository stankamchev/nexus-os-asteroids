# SPDX-License-Identifier: MIT
"""Turns sustained drift into one incident, and a passing spike into none."""
import math

COOLDOWN = 300
MEMORY = 15  # seconds: an alarm comes late, and who caused it may be gone by then
WAKE_LIMIT = 500
WAKE_MEDIA = 3000  # an app that plays a video: 1800 with the video chip, 3800 and more without it
APPS = ("app-", "wayland-wm@", "session-")


class Rule:
    def __init__(self, key, kind, seconds, title, value, limit, unit, blame, heavy_ok=False, media=None):
        self.key, self.kind, self.seconds, self.title = key, kind, seconds, title
        self.value, self.limit, self.unit, self.blame, self.heavy_ok = value, limit, unit, blame, heavy_ok
        self.usual, self.media = limit, media or limit  # playing something is work, not idling
        self.since, self.wait = None, seconds
        self.active = False

    def step(self, now, ctx):
        """True once, when the value has been over its limit for long enough."""
        v = self.value(ctx)
        self.limit = self.media if ctx["profile"] == "media" else self.usual
        # With the screen just off, the chip is still warm from before.
        seconds = 300 if self.key == "score" and ctx["profile"] == "standby" else self.seconds
        self.wait = seconds
        over = v is not None and (v < self.limit if self.key == "score" else v > self.limit)
        if self.heavy_ok and ctx["profile"] == "heavy":
            over = False
        if not over:
            self.since, self.active = None, False
            return False
        if self.since is None:
            self.since = now
        if self.active or now - self.since < seconds:
            return False
        self.active = True
        return True


def rules():
    psi = lambda k, lvl: (lambda c: c["psi"][k][lvl]["avg10"])
    return [
        Rule("cpu", "PERF_SLOWDOWN", 15, "Apps are waiting for the processor", psi("cpu", "some"), 12, "%", "cpu", media=20),
        Rule("memory", "PERF_SLOWDOWN", 15, "The phone is short of memory", psi("memory", "full"), 2, "%", "rss"),
        Rule("io", "PERF_SLOWDOWN", 15, "Apps are waiting for storage", psi("io", "some"), 15, "%", "io"),
        Rule("gpu", "PERF_SLOWDOWN", 30, "Graphics stay at full speed with nothing to do",
             lambda c: c["soc"]["gpu"]["mhz"] if c["profile"] in ("idle", "standby") else None, 1049, "MHz", "gpu"),
        Rule("thermal", "THERMAL", 30, "The chip stays hot", lambda c: c["soc"]["temp"].get("soc"), 44.99, "\u00b0C", "cpu"),
        Rule("drain", "BATTERY_DRAIN", 180, "High battery drain while nothing is going on",
             lambda c: c["battery"].get("rolling", {}).get("idle") if c["profile"] == "idle" and c["battery"].get("discharging") else None,
             450, "mA", "ma", heavy_ok=True),
        # Last, so that a named cause wins over the overall score.
        Rule("score", "PERF_SLOWDOWN", 15, "The phone is well below its baseline", lambda c: c["score"]["score"], 80, "/100", "impact"),
    ]


class Detector:
    def __init__(self):
        self.rules = rules()
        self.cooling = {}
        self.waking = {}
        self.tally, self.seen, self.at = {}, None, None  # (figure, group) -> [weight, the group at its worst]

    def pending(self, now):
        """Something may be starting: worth a closer look, but not for ever, and not for a rule that waits for minutes."""
        return any(r.since is not None and r.wait < 60 and now - r.since < 60 for r in self.rules)

    def near(self, now):
        """A rule is broken, or will be in half a minute: somebody will have to be named."""
        return any(r.active or r.since is not None and now - r.since > r.wait - 30 for r in self.rules)

    def _ready(self, now, key):
        if now < self.cooling.get(key, 0):
            return False
        self.cooling[key] = now + COOLDOWN
        return True

    def remember(self, now, groups):
        """Who used how much in the last moments."""
        if groups is self.seen:
            return
        dt = now - self.at if self.at is not None else 0.0
        self.seen, self.at = groups, now
        fade = math.exp(-dt / MEMORY)
        for k in list(self.tally):
            self.tally[k][0] *= fade
            if self.tally[k][0] < 1:
                del self.tally[k]
        for g in groups:
            for by in ("cpu", "io", "impact"):
                if g[by] > 0 and dt:
                    e = self.tally.setdefault((by, g["key"]), [0.0, g])
                    e[0] += g[by] * min(dt, MEMORY)
                    if g[by] >= e[1][by] * fade:
                        e[1] = g

    def blame(self, groups, by):
        """The one who caused it, even if it has finished meanwhile."""
        past = [e for (b, _), e in self.tally.items() if b == by and e[1]["unit"] != "perfguardd.service"]
        return max(past, key=lambda e: e[0])[1] if past else culprit(groups, by)

    def step(self, now, ctx):
        """ctx: psi, soc, battery, profile, score, groups. Returns new incidents."""
        out, covered = [], False
        self.remember(now, ctx["groups"])
        for r in self.rules:
            fired = r.step(now, ctx)
            if r.key == "score" and (covered or any(x.active for x in self.rules if x is not r)):
                continue
            if not fired:
                continue
            g = self.blame(ctx["groups"], r.blame)
            if self._ready(now, (r.kind, g["key"] if g else r.key)):
                covered = True
                out.append(incident(r.kind, r.key, r.title, r.value(ctx), r.limit, r.unit, r.seconds, g))
        # One program that keeps waking the phone, whatever the totals say.
        busy = set()
        if ctx["battery"].get("discharging"):
            for g in ctx["groups"]:
                limit = WAKE_MEDIA if ctx["profile"] == "media" and g["unit"].startswith(APPS) else WAKE_LIMIT
                if g["wake"] > limit and g["key"] != "kernel":
                    busy.add(g["key"])
                    since = self.waking.setdefault(g["key"], now)
                    if since is not None and now - since >= 60:
                        self.waking[g["key"]] = None  # told; quiet until it calms down
                        if self._ready(now, ("BATTERY_DRAIN", g["key"])):
                            out.append(incident("BATTERY_DRAIN", "wakeups", "One program keeps waking the phone", g["wake"], limit, "wakes/s", 60, g))
        for k in [k for k in self.waking if k not in busy]:
            del self.waking[k]
        return out


def culprit(groups, by):
    """The group that stands out in the figure that broke the rule."""
    if by == "ma":
        rank = lambda g: g["cpu"] + 1.5 * g["gpu"]
    else:
        rank = lambda g: g[by]
    own = [g for g in groups if g["unit"] != "perfguardd.service" and rank(g) > 0]
    return max(own, key=rank, default=None)


def incident(kind, rule, title, value, limit, unit, seconds, group):
    return {"kind": kind, "rule": rule, "title": title, "value": round(value, 1), "limit": round(limit), "unit": unit,
            "sustained_s": seconds, "culprit": group}


def after_incident(found):
    """Something from watch.py: higher than before a repair, though within the usual limits."""
    key, figure, old, now, limit, seconds, g = found
    if figure == "temp":
        i = incident("THERMAL", "after", "The phone is hotter since a repair", now, limit, "\u00b0C", seconds, g)
        i["note"] = f"{old:.0f} \u00b0C at most before it, now {now:.0f} \u00b0C."
    else:
        i = incident("PERF_SLOWDOWN", "after", f"{g['name']} works harder since a repair", now, limit, "% CPU", seconds, g)
        i["note"] = f"{old:.0f}% of a core at most before it, now {now:.0f}%."
    i["watch"] = key
    return i


def standby_incident(window, limit=100, minimum=600, usual=None):
    """A finished sleep that used too much. Short sleeps and doubtful figures don't count. usual: what it was before a repair."""
    if not window or not window["discharging"] or window["ma"] is None or window["seconds"] < minimum:
        return None
    if window["ma"] - window["error_ma"] <= limit and usual is None:
        return None
    src = window["wakeups"] or window["irqs"]
    name = src[0][0] if src else "unknown"
    g = {"key": "sleep:" + name, "name": name, "unit": "wakeup source", "pid": 0, "start": 0, "cpu": 0, "rss": 0, "io": 0, "gpu": 0,
         "wake": round(src[0][1] / max(1, window["seconds"]), 2) if src else 0, "impact": 100, "level": "IMPACT: HIGH", "ma": round(window["ma"] - 65),
         "critical": True, "pids": 0}
    i = incident("BATTERY_DRAIN", "standby", "The phone used too much battery while asleep" if usual is None else "Sleep uses more battery since a repair", window["ma"], limit, "mA", window["seconds"], g)
    if usual is not None:
        i["note"] = f"Usually about {usual:.0f} mA while asleep, this time {window['ma']:.0f} mA."
    return i
