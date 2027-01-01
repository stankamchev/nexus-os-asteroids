# SPDX-License-Identifier: MIT
"""What solved a fault, kept for the next time. One rule for each fault; it holds no secrets and no private paths.
The files and commands themselves stay with the repair of that case, in the owner's folder."""
import contextlib
import json
import time

from nexuscheck import repair
from perfguard.report import acting_as

DAY = 86400
TIMES = 3  # so often a day is enough: then it needs a better repair
LOOKS = 5  # questions a day the AI may get by itself


class Rules:
    def __init__(self, cases, home, undo_root=None):
        self.cases, self.home, self.undo_root = cases, home, undo_root
        self.file = cases.dir.rsplit("/", 1)[0] + "/learned.json"
        self.rules, self.auto, self.looks = {}, False, []
        with acting_as(cases.uid, cases.gid), contextlib.suppress(OSError, ValueError, TypeError, AttributeError):
            with open(self.file) as f:
                d = json.load(f)
            self.rules, self.auto, self.looks = dict(d.get("rules", {})), d.get("auto") is True, list(d.get("looks", []))

    def save(self):
        with acting_as(self.cases.uid, self.cases.gid):
            self.cases._write(self.file, json.dumps({"auto": self.auto, "looks": self.looks, "rules": self.rules}, ensure_ascii=False, indent=1))

    def learn(self, c, now=None):
        """The case was solved by a repair, or an agent found out what it was."""
        now, old = now or time.time(), self.rules.get(c["fp"], {})
        r = c.get("repair") or {}
        self.rules[c["fp"]] = {"case": c["case"], "layer": c["layer"], "name": c["name"], "code": c["code"], "title": c["title"], "note": c["note"], "t": now,
                               "changed": [f["path"] for f in r.get("files", [])] + ["package " + p[0] for p in r.get("packages", [])], "commands": c.get("commands", []),
                               "held": False, "good": old.get("good", 0), "bad": old.get("bad", 0), "times": [t for t in old.get("times", []) if t > now - 30 * DAY] + [now]}
        self.save()

    def forget(self, fp, case=None):
        r = self.rules.get(fp)
        if r and case in (None, r["case"]):
            del self.rules[fp]
            self.save()
            return True
        return False

    def settle(self, now):
        """A repair that lasted a day was a good one."""
        for r in self.rules.values():
            if not r["held"] and now - r["t"] > DAY:
                r["held"], r["good"] = True, r["good"] + 1
                self.save()

    def used(self):
        """Cases whose repair must be kept."""
        return {r["case"] for r in self.rules.values()}

    def known(self, c, now=None):
        """What is known about this new case, or None."""
        now, r = now or time.time(), self.rules.get(c["fp"])
        exact = r is not None
        if not exact:
            r = max((x for x in self.rules.values() if (x["layer"], x["name"], x["code"]) == (c["layer"], c["name"], c["code"])), key=lambda x: x["t"], default=None)
            if not r:
                return None
        today = sum(1 for t in r["times"] if t > now - DAY)
        taken = any(repair.fits(f) for m in map(repair.read, repair.steps(r["case"], self.undo_root)) if m for f in m.get("files", []))
        with acting_as(self.cases.uid, self.cases.gid):
            m = repair.read(repair.own(self.home, r["case"])) or {}
            taken = taken or any(repair.fits(f) for f in m.get("files", []))  # something put the old file back
        again = taken or bool(m.get("commands"))
        if exact and not taken and now - r["t"] < DAY:  # the repair is in place, and it happened all the same
            r["bad"] += 1
            self.save()
        return {"case": r["case"], "note": r["note"], "commands": r["commands"], "changed": r["changed"], "t": r["t"], "good": r["good"], "bad": r["bad"], "today": today, "exact": exact,
                "repeat": exact and again and today < TIMES and m.get("state") == "done"}

    def may_look(self, now=None):
        """Whether the AI may look at a new fault by itself. Counts it if so."""
        now = now or time.time()
        self.looks = [t for t in self.looks if t > now - DAY]
        if not self.auto or len(self.looks) >= LOOKS:
            return False
        self.looks.append(now)
        self.save()
        return True

    def rows(self):
        return [{"fp": fp, **{k: r[k] for k in ("case", "layer", "title", "note", "t", "held", "good", "bad", "changed", "commands")}} for fp, r in sorted(self.rules.items(), key=lambda x: -x[1]["t"])]
