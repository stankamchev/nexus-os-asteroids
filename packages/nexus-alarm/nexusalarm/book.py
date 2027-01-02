# SPDX-License-Identifier: MIT
"""What is set, what is due, and what comes next. Knows nothing about sound or sleep."""
import datetime as dt
import json
import os
import re
import sys
import time

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
KINDS = ["alarm", "timer", "reminder"]
LATE = 600       # this late still rings; later it becomes a notification
RINGS = {"alarm": 600, "timer": 600, "reminder": 60}
SNOOZE = 600
AGAIN = 3        # how often it comes back by itself when nobody answers
SANE = 1767225600  # before 2026 the clock has not been set yet (this phone starts in 1970)
MOST = 100


class Refused(Exception):
    """A plain sentence for the person who asked."""


class Clock:
    def __init__(self):
        with open("/proc/sys/kernel/random/boot_id") as f:
            self.id = f.read().strip()

    def now(self):
        return time.time()

    def boot(self):
        return time.clock_gettime(time.CLOCK_BOOTTIME)


def stamp(day, clock):
    """Local wall time to unix seconds. An hour that summer time skips rings as much later; one that comes twice rings the first time."""
    h, m = map(int, clock.split(":"))
    return int(dt.datetime(day.year, day.month, day.day, h, m).timestamp())


def hhmm(unix):
    return time.strftime("%H:%M", time.localtime(unix))


def a_time(text):
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(text), re.ASCII)
    if not m:
        raise Refused("The time must look like 07:30.")
    return f"{int(m[1]):02}:{m[2]}"


def a_date(text):
    try:
        return dt.datetime.strptime(str(text), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise Refused("The date must look like 2027-01-31.") from None


def a_name(text):
    return re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", str(text or "")).strip()[:200]


class Book:
    def __init__(self, folder, clock):
        self.path, self.clock = os.path.join(folder, "state.json"), clock
        self.items, self.notices, self.last_id = [], [], 0
        self.load()

    # -- keeping
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.items, self.notices, self.last_id = d["items"], d["notices"], d["last_id"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, LookupError, TypeError) as e:
            log(f"the list cannot be read: {e}")
            try:
                os.replace(self.path, self.path + ".bad")
            except OSError:
                pass
            self.notices.append("The list of alarms was damaged and is empty now. Please set your alarms again.")

    def save(self):
        """In one step and really on the storage: an alarm has to survive an empty battery."""
        new = self.path + ".new"
        with open(new, "w", encoding="utf-8") as f:
            json.dump({"items": self.items, "notices": self.notices[-20:], "last_id": self.last_id}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, self.path)
        folder = os.open(os.path.dirname(self.path), os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)

    # -- time
    def now(self):
        return int(self.clock.now())

    def ready(self):
        return self.clock.now() >= SANE

    def deadline(self, seconds):
        """So many seconds from now. Counted from the start of the phone, so that setting the clock does not change it."""
        return {"at": round(self.clock.now() + seconds), "boot": self.clock.boot() + seconds, "id": self.clock.id}

    def when(self, d):
        if d and d["id"] == self.clock.id:
            return round(self.clock.now() + d["boot"] - self.clock.boot())
        return d["at"] if d else None

    def occurrence(self, i, after=None):
        """The first time after the one that is done with, whatever the time zone is now."""
        if i["kind"] == "timer":
            return self.when(i["due"])
        after = i["after"] if after is None else after
        if i["date"]:
            t = stamp(dt.date.fromisoformat(i["date"]), i["time"])
            return t if t > after else None
        day = dt.date.fromtimestamp(after)
        for n in range(9):
            d = day + dt.timedelta(n)
            if not i["days"] or DAYS[d.weekday()] in i["days"]:
                t = stamp(d, i["time"])
                if t > after:
                    return t

    def coming(self, i):
        """When this one rings next, or None."""
        times = [self.when(i["snooze"]), self.occurrence(i) if i["on"] else None]
        return min((t for t in times if t is not None), default=None)

    def next(self):
        """For next.json: the next alarm, and the next of anything."""
        if not self.ready():
            return {"alarm": None, "any": None}
        t = [(i["kind"], self.coming(i)) for i in self.items]
        return {"alarm": min((x for k, x in t if k == "alarm" and x), default=None), "any": min((x for _, x in t if x), default=None)}

    def wake(self):
        """The next moment look() has something to do."""
        times = [self.next()["any"], *(self.when(i["end"]) for i in self.items)]
        return min((t for t in times if t), default=None)

    # -- what happens
    def ringing(self):
        r = sorted((i for i in self.items if i["end"]), key=lambda i: KINDS.index(i["kind"]))
        if not r:
            return None
        return {"id": r[0]["id"], "kind": r[0]["kind"], "name": ", ".join(i["name"] for i in r if i["name"]), "at": r[0]["at"]}

    def look(self):
        """Ring what is due, end what rang long enough, and note what was missed. Call it after every wake-up."""
        if not self.ready():
            return
        before = json.dumps([self.items, self.notices])
        now = self.now()
        for i in list(self.items):
            if i["after"] > now + 3600:  # the clock was wrong, far ahead. A small step back must not ring twice.
                i["after"] = now
            if i["end"] and (t := self.when(i["end"])) <= now:
                self.unanswered(i, now - t)
            if i["snooze"] and (t := self.when(i["snooze"])) <= now:
                i["snooze"] = None
                if now - t <= LATE:
                    self.begin(i, t)
                else:
                    self.missed(i, i["rang"])
            if i["on"] and (t := self.occurrence(i)) is not None and t <= now:
                if i["days"]:
                    # Off for weeks: only the last one counts.
                    while (n := self.occurrence(i, t)) is not None and n <= now:
                        t = n
                i["after"], i["due"] = t, None
                if not i["days"]:
                    i["on"] = False
                i["again"], i["snooze"], i["rang"] = 0, None, t
                if now - t <= LATE:
                    self.begin(i, t)
                else:
                    self.missed(i, t)
        if json.dumps([self.items, self.notices]) != before:
            try:
                self.save()
            except OSError as e:  # a full storage must not keep it from ringing
                log(f"the list cannot be saved: {e}")

    def begin(self, i, t):
        """t: when it had to ring this time. i["rang"] stays the time that was set, also after a snooze."""
        i["at"], i["end"] = t, self.deadline(RINGS[i["kind"]])

    def unanswered(self, i, late):
        i["end"] = None
        if i["again"] < AGAIN and late <= LATE:
            i["again"] += 1
            i["snooze"] = self.deadline(SNOOZE)
        else:
            self.missed(i, i["rang"])

    def missed(self, i, t):
        what = {"alarm": "Missed alarm", "timer": "A timer ended", "reminder": "Reminder"}[i["kind"]]
        day = "" if dt.date.fromtimestamp(t) == dt.date.fromtimestamp(self.now()) else time.strftime("%Y-%m-%d ", time.localtime(t))
        self.notices.append(f"{what}, {day}{hhmm(t)}" + (f": {i['name']}" if i["name"] else ""))
        self.finish(i)

    def finish(self, i):
        i["end"] = i["snooze"] = None
        i["again"] = 0
        if i["kind"] != "alarm" and not i["on"] and i in self.items:
            self.items.remove(i)

    # -- orders
    def new(self, kind, **kw):
        if not self.ready():
            raise Refused("The clock of the phone is not set yet. Try again when it is.")
        if len(self.items) >= MOST:
            raise Refused(f"There are already {MOST}. Remove some first.")
        self.last_id += 1
        i = {"id": self.last_id, "kind": kind, "time": None, "days": [], "date": None, "name": "", "on": True, "after": self.now(),
             "due": None, "snooze": None, "end": None, "rang": None, "at": None, "again": 0, **kw}
        if kind != "timer" and self.occurrence(i) is None:
            self.last_id -= 1
            raise Refused("That time is already over.")
        self.items.append(i)
        return i

    def add(self, time, days=(), date=None, name=""):
        days = list(days or ())
        if bad := [d for d in days if d not in DAYS]:
            raise Refused(f"Unknown day: {bad[0]}. Days are {', '.join(DAYS)}.")
        if days and date:
            raise Refused("Give either days or a date.")
        kw = {"time": a_time(time), "days": [d for d in DAYS if d in days], "date": a_date(date) if date else None, "name": a_name(name)}
        for i in self.items:  # the same one again is switched on, not added twice
            if i["kind"] == "alarm" and all(i[k] == v for k, v in kw.items()) and self.ready():
                return i if i["on"] else self.switch(i["id"], True)
        return self.new("alarm", **kw)

    def timer(self, seconds, name=""):
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 1 <= seconds <= 7 * 86400:
            raise Refused("A timer takes 1 second to 7 days.")
        return self.new("timer", due=self.deadline(seconds), name=a_name(name))

    def remind(self, text, at):
        day, _, clock = str(at).partition(" ")
        if not a_name(text):
            raise Refused("What should it remind you of?")
        return self.new("reminder", date=a_date(day), time=a_time(clock), name=a_name(text))

    def find(self, id):
        for i in self.items:
            if i["id"] == id:
                return i
        raise Refused(f"There is no number {id}.")

    def remove(self, id):
        i = self.find(id)
        self.items.remove(i)
        return i

    def switch(self, id, on):
        i = self.find(id)
        if i["kind"] == "timer":
            raise Refused("A timer cannot be switched. Remove it instead.")
        if on and not i["on"]:
            if not self.ready():
                raise Refused("The clock of the phone is not set yet. Try again when it is.")
            if self.occurrence(i, self.now()) is None:
                raise Refused("That time is already over.")
            i["after"] = self.now()
        if not on:
            i["end"] = i["snooze"] = None
        i["on"], i["again"] = on, 0
        return i

    def snooze(self, minutes=None):
        minutes = SNOOZE // 60 if minutes is None else minutes
        if not isinstance(minutes, int) or isinstance(minutes, bool) or not 1 <= minutes <= 180:
            raise Refused("Snooze takes 1 to 180 minutes.")
        r = [i for i in self.items if i["end"]]
        if not r:
            raise Refused("Nothing is ringing.")
        for i in r:
            i["end"], i["again"], i["snooze"] = None, 0, self.deadline(minutes * 60)
        return r

    def stop(self):
        """What rings, and what would come back from a snooze."""
        r = [i for i in self.items if i["end"]] or [i for i in self.items if i["snooze"]]
        if not r:
            raise Refused("Nothing is ringing.")
        for i in r:
            self.finish(i)
        return r

    def shown(self, i):
        n = self.coming(i) if self.ready() else None
        t, date = i["time"], i["date"]
        if i["kind"] == "timer":
            t = hhmm(n or i["rang"] or i["due"]["at"])
        return {"id": i["id"], "kind": i["kind"], "time": t, "days": i["days"], "date": date, "name": i["name"], "on": i["on"] or bool(i["snooze"]), "next": n}


def log(text):
    print("nexus-alarm: " + text, file=sys.stderr, flush=True)
