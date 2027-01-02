# SPDX-License-Identifier: MIT
"""Decides how far to charge. It opens no files and looks at no clock, so a whole night can be tested in a moment.

Settings and everything learned live in one dict, see fresh(). decide() gets it, and gives back the new one and an answer.
"""
import copy
import math
from collections import namedtuple
from datetime import datetime, timedelta

Time = namedtuple("Time", "wall boot id")  # the clock, seconds since start-up with sleep counted, which start-up

MIN = 55                  # the driver takes no goal under this
HOT, COOL = 42.0, 38.0    # °C: pause at the first, go on at the second
BEFORE = 30 * 60          # full this long before the alarm
AFTER = 60 * 60           # and kept full this long after it
STILL = 5 * 60            # a charger must do something this long before it counts
SAME = 2 * 60             # cable back within this time: still the same stay, or only a bad contact
GAP = 45 * 60             # no look for longer than this: the charging speed is not known
CYCLES, DAYS = 10, 30     # a full charge at least this often, so the percentage stays right
NIGHTS, AGREE = 7, 45     # nights needed for a habit, and how many minutes they may differ
CLOCK_SET = 1767225600    # an earlier time means the clock is not set yet
# Minutes for the 5% from here on, before this phone has shown its own. A weak charger needs over 2 hours from 80%.
GUESS = {75: 20, 80: 30, 85: 30, 90: 35, 95: 45}


def fresh():
    return {"limit": 80, "auto": True,
            "now": None,       # "stay": to 100% until unplugged, "next": asked for while unplugged
            "stay": None,      # [start-up, seconds] of the plugging in
            "left": None,      # seconds of the unplugging, until the next plugging in
            "unplugs": [],     # [clock, minute of the day] of mornings
            "full": None,      # [clock, cycle count] of the last full charge
            "bands": {},       # "80": the last minutes it took from 80 to 85%
            "obeys": None, "resumes": None,  # stops at the goal; starts again when the goal is raised
            "stopped": False,  # it has held at a goal since the cable went in
            "fill": None,      # [moment, why] of a charge to 100% that has begun
            # Below: only while the program runs.
            "goal": None,      # what the charger was last told
            "hot": None,       # the goal while it is too hot
            "watch": None,     # [what the charger does, goal, seconds since when]
            "stuck": False,    # it should charge but does not
            "marks": [], "seen": 0}            # [seconds, percent] while charging; seconds of the last look


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


SAVED = {
    "limit": lambda v: type(v) is int and v in range(80, 101, 5),
    "auto": lambda v: type(v) is bool,
    "now": lambda v: v in (None, "stay", "next"),
    "stay": lambda v: v is None or len(v) == 2 and type(v[0]) is str and number(v[1]),
    "left": lambda v: v is None or number(v),
    "unplugs": lambda v: type(v) is list and all(len(u) == 2 and number(u[0]) and number(u[1]) for u in v),
    "full": lambda v: v is None or len(v) == 2 and number(v[0]) and (v[1] is None or number(v[1])),
    "bands": lambda v: all(k in map(str, GUESS) and x and all(map(number, x)) for k, x in v.items()),
    "obeys": lambda v: v is None or type(v) is bool,
    "resumes": lambda v: v is None or type(v) is bool,
    "stopped": lambda v: type(v) is bool,
    "fill": lambda v: v is None or len(v) == 2 and number(v[0]) and v[1] in ("alarm", "habit", "monthly"),
}


def remembered(saved):
    """A usable dict out of whatever was in the file."""
    m = fresh()
    for key, good in SAVED.items():
        try:
            if key in saved and good(saved[key]):
                m[key] = saved[key]
        except (TypeError, AttributeError):
            pass
    return m


def order(m, words, plugged):
    """Carries out one order of the owner. Returns what is wrong with it, or None."""
    match words:
        case ["limit", n] if n in ("80", "85", "90", "95", "100"):
            m["limit"] = int(n)
        case ["auto", ("on" | "off") as x]:
            m["auto"] = x == "on"
        case ["now"]:
            m["now"] = "stay" if plugged else "next"
        case ["now", "off"]:
            m["now"] = None
        case _:
            return "I know: limit 80, 85, 90, 95 or 100; auto on or off; now; now off."


def coming(t, minute):
    """The next time after t when the clock shows this minute of the day."""
    day = datetime.fromtimestamp(t).replace(hour=0, minute=0, second=0, microsecond=0)
    return next(x for d in range(3) if (x := (day + timedelta(days=d, minutes=minute)).timestamp()) > t)


def evening(t):
    """When a stay that began at t becomes a stay for the night."""
    return t if not 6 <= datetime.fromtimestamp(t).hour < 21 else coming(t, 21 * 60)


def need(percent, bands):
    """Seconds from here to full. The slowest of the last charges counts: being early is harmless."""
    lows = (max(75, p // 5 * 5) for p in range(percent, 100))
    return sum(max(bands.get(str(x), [GUESS[x]])) * 12 for x in lows)


def habit(unplugs, t):
    """The usual minute of unplugging, if there are enough nights and they agree."""
    minutes = sorted(u[1] for u in unplugs if 0 <= t - u[0] < DAYS * 86400)
    if len(minutes) < NIGHTS:
        return None
    usual = minutes[len(minutes) // 2]
    return usual if sum(abs(x - usual) <= AGREE for x in minutes) >= 0.8 * len(minutes) else None


def plan(m, t, alarm, cycle):
    """(moment, why) of the next time it should have been full for half an hour, or None."""
    last, count = m["full"]
    due = t.wall - last >= DAYS * 86400 or None not in (cycle, count) and cycle - count >= CYCLES
    monthly = (coming(t.wall, 6 * 60) + BEFORE, "monthly") if due else None
    if monthly and m["resumes"] is False:
        return monthly  # this one goes straight to 100%, see decide(); the others may never come so far
    if m["auto"]:
        usual = habit(m["unplugs"], t.wall)
        usual = None if usual is None else coming(t.wall, usual)
        # An alarm long after the usual time is for something else.
        if alarm and t.wall < alarm < (usual + 5 * 3600 if usual else t.wall + 86400):
            return alarm, "alarm"
        if usual:
            return usual, "habit"
    return monthly


def arrive(m, t):
    """On the cable: the same stay as before, or a new one?"""
    s, left = m["stay"], m["left"]
    if s and s[0] == t.id and (left is None or 0 <= t.boot - left <= SAME):
        if left is not None:
            m["left"], m["stopped"], m["watch"] = None, False, None
        return
    if s and s[0] == t.id:
        on, off = (t.wall - (t.boot - x) for x in (s[1], left))
        d = datetime.fromtimestamp(off)
        if on > CLOCK_SET and off - on >= 7200 and evening(on) <= off and 4 <= d.hour < 12:
            others = [u for u in m["unplugs"] if datetime.fromtimestamp(u[0]).date() != d.date()]
            m["unplugs"] = (others + [[round(off), d.hour * 60 + d.minute]])[-14:]
    if left is not None or not s:
        m["now"] = "stay" if m["now"] == "next" else None
    m.update(stay=[t.id, t.boot], left=None, fill=None, hot=None, watch=None, stopped=False, stuck=False, marks=[])


def observe(m, t, bat):
    """Learns from what the charger does: does it stop, does it start again, how fast is it?"""
    goal, percent, status, ua = m["goal"], bat["percent"], bat["status"], bat["ua"]
    charging = status == "Charging" and (ua is None or ua > 20000)
    what = None
    if goal:
        if charging:
            what = "over" if percent >= goal + 3 else "works" if percent < goal else None
        elif status != "Charging" and goal - 5 <= percent < 95:
            what = "held"
        elif status in ("Full", "Not charging") and percent < goal - 5:
            what = "stuck"  # so low that the charger should have started again
    if not m["watch"] or m["watch"][:2] != [what, goal]:
        m["watch"] = [what, goal, t.boot]
    ripe = t.boot - m["watch"][2] >= STILL
    m["stopped"] = m["stopped"] or what == "held" and t.boot - m["watch"][2] >= 60  # not the first moment on the cable
    m["stuck"] = what == "stuck" and ripe
    if ripe and what in ("over", "held"):
        m["obeys"] = what == "held"
    if ripe and m["stopped"] and what in ("works", "stuck"):
        m["resumes"] = what == "works"

    marks = m["marks"]
    if not charging or marks and (percent < marks[-1][1] or t.boot - m["seen"] > GAP):
        marks.clear()
    m["seen"] = t.boot
    if charging and (not marks or percent > marks[-1][1]):
        marks.append([t.boot, percent])
        for low in GUESS:
            if len(marks) > 1 and marks[0][1] <= low and marks[-2][1] < low + 5 <= percent:
                took = (when(marks, low + 5) - when(marks, low)) / 60
                m["bands"][str(low)] = (m["bands"].get(str(low), []) + [round(min(90, max(3, took)), 1)])[-5:]


def when(marks, percent):
    """The second at which the battery had this percentage."""
    for (a, p), (b, q) in zip(marks, marks[1:]):
        if p <= percent <= q:
            return a + (b - a) * (percent - p) / (q - p)


def decide(t, bat, alarm, mem):
    """bat: percent, status, ua, temp, cycle, plugged. Returns (the new mem, the answer).

    The answer has what state.json shows, and "wake": when the phone must be woken, or None.
    """
    m = copy.deepcopy(mem)
    out = {"limit": m["limit"], "auto": m["auto"], "plugged": bat["plugged"], "percent": bat["percent"],
           "goal": m["limit"], "why": "off" if m["limit"] == 100 else "limit", "full_at": None, "obeys": m["obeys"], "text": "", "wake": None}
    if not bat["plugged"]:
        if m["stay"] and m["left"] is None:
            m["left"] = t.boot
        full = m["now"] == "next" or m["limit"] == 100
        out["goal"] = 100 if full else m["limit"]
        if m["now"] == "next":
            out["why"] = "now"
        out["text"] = f"Charges to {100 if full else m['limit']}% next time."
        return m, out

    arrive(m, t)
    observe(m, t, bat)
    if bat["percent"] == 99 and bat["status"] == "Full":
        bat = bat | {"percent": 100}
    percent, limit, cycle, known = bat["percent"], m["limit"], bat["cycle"], t.wall > CLOCK_SET
    if known and (not m["full"] or percent >= 100 and abs(t.wall - m["full"][0]) > 43200):
        m["full"] = [round(t.wall), cycle]
    if known and None not in (cycle, m["full"][1]) and cycle < m["full"][1]:
        m["full"][1] = cycle

    left = need(percent, m["bands"])
    since = t.wall - (t.boot - m["stay"][1])
    next_, cannot = plan(m, t, alarm, cycle) if known and limit < 100 else None, False
    fill, begun = m["fill"], m["fill"] is not None
    if fill and not (next_ and next_[1] == fill[1] and abs(next_[0] - fill[0]) <= 60) and not fill[0] - BEFORE <= t.wall < fill[0] + AFTER:
        fill = None  # the alarm was moved or deleted, or it is long over. Switched off shortly before it rings, it still counts.
    if next_ and not fill:
        start = max(next_[0] - BEFORE - left, since)
        night = evening(since)
        if m["resumes"] is False and (m["stopped"] or next_[1] != "monthly"):
            # Holding now would mean never getting further. Only a charge that has to go on at once can work.
            cannot = start >= night and (m["stopped"] or t.wall < start)
        elif m["resumes"] is False:
            start = night
        if start >= night and not cannot:
            # Once begun, a small change of the alarm is no reason to stop and start again.
            if t.wall >= start - (3600 if begun else 30):
                fill = list(next_)
            else:
                out["wake"] = start
    m["fill"] = fill

    if m["now"] == "stay":
        out["goal"], out["why"] = 100, "now"
    elif fill:
        out["goal"], out["why"] = 100, fill[1]
    temp = bat["temp"]
    hot = temp is not None and (temp >= HOT or m["hot"] and temp > COOL)
    if hot and m["resumes"] is not False:
        # Never higher again while it is hot, or it would go up and down with the percentage.
        m["hot"] = min(out["goal"], max(MIN, percent // 5 * 5), m["hot"] or 100)
        out.update(goal=m["hot"], why="hot")
    else:
        m["hot"] = None

    target = fill or out["wake"] and next_
    if percent < 100 and not m["stuck"] and out["why"] != "hot" and (out["goal"] == 100 or target):
        out["full_at"] = math.ceil(max(t.wall + left, target[0] - BEFORE if target else 0) / 300) * 300
    out["obeys"] = m["obeys"]
    out["text"] = words(m, bat, out, cannot)
    return m, out


def words(m, bat, out, cannot):
    goal, why = out["goal"], out["why"]
    if m["stuck"]:
        return "Charging does not start again by itself. Unplug the cable and plug it in once."
    if m["obeys"] is False and goal < 100:
        return f"The charger does not obey: it should stop at {goal}% but goes on."
    if why == "hot":
        end = "Charging waits until it has cooled down." if bat["percent"] >= goal else f"Until it has cooled down it charges to {goal}% only."
        return f"The battery is hot. {end}"
    if goal == 100 and bat["percent"] >= 100:
        return "Full."
    text = {"limit": f"Stops at {goal}%.", "off": "Charges to 100%.", "now": "Charges to 100% this time.", "alarm": "Charges to 100% for your alarm.",
            "habit": "Charges to 100% for the morning.", "monthly": "Charges to 100% once, so the percentage stays right."}[why]
    if out["full_at"]:
        text += datetime.fromtimestamp(out["full_at"]).strftime(" Full by %H:%M.")
    if cannot:
        text += " It can't be filled later in the night, because charging starts again only after the cable was out."
    return text
