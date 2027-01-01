# SPDX-License-Identifier: MIT
"""What a healthy SM7635 looks like, and how far from it the phone is."""
import json
import os
import statistics

CAPACITY_NOTE = "5000 mAh"
GPU_CAP = 1050
# axis: (ideal, limit). At the ideal nothing is lost; at the limit the axis counts as broken.
SEED = {
    "idle": {"cpu": (2, 12), "mem": (0, 2), "io": (2, 15), "gpu": (264, 1050), "ram": (4.5, 9), "temp": (36, 45), "fps": (0, 30), "ma": (250, 450)},
    "interactive": {"cpu": (4, 14), "mem": (0, 2), "io": (4, 18), "gpu": (1050, 1051), "ram": (6, 9.5), "temp": (40, 48), "fps": (5, 40), "ma": (600, 1100)},
    "heavy": {"cpu": (10, 30), "mem": (0.5, 4), "io": (10, 30), "gpu": (1050, 1051), "ram": (7.5, 10), "temp": (50, 70), "fps": (10, 50), "ma": (1200, 2200)},
    # Measured over an hour of YouTube in Brave on the video chip: 11-12 % CPU stall, 42 degrees, 733 mA.
    "media": {"cpu": (10, 20), "mem": (0, 2), "io": (4, 18), "gpu": (1050, 1051), "ram": (6, 9.5), "temp": (42, 48), "fps": (5, 40), "ma": (750, 1100)},
    "standby": {"cpu": (2, 12), "mem": (0, 2), "io": (2, 15), "gpu": (264, 1050), "ram": (4.5, 9), "temp": (34, 42), "fps": (0, 100), "ma": (65, 100)},
}
STANDBY = {"ma": 65, "mw": 250, "pct_hr": 1.3, "adsp_island_pct": 90}
WEIGHTS = {"cpu": .24, "gpu": .10, "mem": .14, "ram": .06, "io": .16, "fps": .08, "temp": .12, "ma": .10}
LABELS = {"cpu": ("CPU stall", "%"), "mem": ("Memory stall", "%"), "io": ("Storage stall", "%"), "gpu": ("GPU clock", "MHz"),
          "ram": ("RAM used", "GB"), "temp": ("SoC temperature", "\u00b0C"), "fps": ("Refreshes without a new frame (normal when little moves)", "%"), "ma": ("Battery drain", "mA")}


def penalty(value, ideal, limit):
    """0 up to the ideal, 0.4 at the limit, 1 at three times that distance."""
    if value is None or value <= ideal:
        return 0.0
    x = (value - ideal) / (limit - ideal)
    return 0.4 * x if x <= 1 else min(1.0, 0.4 + 0.3 * (x - 1))


class Baseline:
    def __init__(self, path=None):
        self.path = path
        self.targets = {p: dict(v) for p, v in SEED.items()}
        self.calibrated = None
        self.load()

    def load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            for prof, axes in d["targets"].items():
                for axis, (ideal, limit) in axes.items():
                    if prof in self.targets and axis in self.targets[prof] and ideal < limit:
                        self.targets[prof][axis] = (ideal, limit)
            self.calibrated = d.get("calibrated")
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            pass

    def save(self):
        tmp = self.path + ".new"
        with open(tmp, "w") as f:
            json.dump({"calibrated": self.calibrated, "device": "asteroids / SM7635", "targets": self.targets}, f, indent=1)
        os.replace(tmp, self.path)

    def calibrate(self, samples, when):
        """Learn the idle ideals from a quiet window. Raises ValueError if it was not quiet."""
        if len(samples) < 5:
            raise ValueError("too few samples")
        med = {k: statistics.median(s[k] for s in samples if s.get(k) is not None)
               for k in SEED["idle"] if any(s.get(k) is not None for s in samples)}
        for axis in ("cpu", "mem", "io", "temp"):
            limit = SEED["idle"][axis][1]
            if med.get(axis, 0) > limit:
                raise ValueError(f"the phone is busy: {LABELS[axis][0]} is {med[axis]:.1f}{LABELS[axis][1]}")
        out = {}
        for axis, (ideal, limit) in SEED["idle"].items():
            v = med.get(axis)
            # A worse phone must not become its own ideal: move at most a third of the way to the limit.
            out[axis] = (ideal if v is None or axis == "gpu" else round(max(ideal, min(v, ideal + (limit - ideal) / 3)), 2), limit)
        self.targets["idle"] = out
        self.calibrated = when
        if self.path:
            self.save()
        return out

    def score(self, profile, live):
        """live: {axis: value or None}. Returns score, drift and each axis for the drawing."""
        t = self.targets[profile]
        pens = {a: penalty(live.get(a), *t[a]) for a in WEIGHTS}
        weighted = sum(WEIGHTS[a] * p for a, p in pens.items())
        # One badly broken thing must not drown among seven healthy ones.
        loss = min(1.0, 0.6 * max(pens.values()) + 0.4 * weighted)
        score = round(100 * (1 - loss))
        return {"score": score, "drift": score - 100, "worst": max(pens, key=pens.get) if loss else None,
                "axes": {a: {"live": live.get(a), "ideal": t[a][0], "limit": t[a][1], "penalty": round(pens[a], 3)} for a in WEIGHTS}}


def axes_of(psi, soc, battery, profile):
    """The eight figures the score is made of."""
    fps = soc["fps"]
    missed = None
    # Only judged while a finger is moving and the panel is asked for every refresh.
    if soc["touch"] > 20 and fps["refresh"] >= 100:
        missed = round(max(0.0, 100 * (1 - fps["drawn"] / fps["refresh"])), 1)
    roll = battery.get("rolling") or {}
    ma = None
    if battery.get("discharging"):
        ma = roll.get("idle" if profile == "idle" else "active") or battery.get("ma")
    return {"cpu": psi["cpu"]["some"]["avg10"], "mem": psi["memory"]["full"]["avg10"], "io": psi["io"]["some"]["avg10"],
            "gpu": soc["gpu"]["mhz"], "ram": soc["ram"]["used"], "temp": soc["temp"].get("soc"), "fps": missed, "ma": ma}


class Profile:
    """standby / idle / media / interactive / heavy, without flickering between them."""

    def __init__(self):
        self.touched = self.busy_since = self.playing_since = self.played = None
        self.name = "idle"

    def update(self, now, soc):
        if soc["touch"] > 0:
            self.touched = now
        if soc["cpu"]["load"] >= 40:
            self.busy_since = self.busy_since if self.busy_since is not None else now
        elif soc["cpu"]["load"] < 30:
            self.busy_since = None
        if soc.get("playing"):
            self.playing_since = self.playing_since if self.playing_since is not None else now
            self.played = now
        elif self.played is not None and now - self.played >= 10:  # a pause between two videos
            self.playing_since = self.played = None
        media = self.playing_since is not None and now - self.playing_since >= 10  # not for the sound of a message
        if soc["screen"] and self.busy_since is not None and now - self.busy_since >= 10:
            self.name = "heavy"
        elif media:
            self.name = "media"
        elif not soc["screen"]:
            self.name = "standby"
        elif self.touched is not None and now - self.touched < 30:
            self.name = "interactive"
        else:
            self.name = "idle"
        return self.name
