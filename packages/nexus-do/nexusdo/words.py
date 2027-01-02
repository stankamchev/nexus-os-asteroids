# SPDX-License-Identifier: MIT
"""Numbers, times and days in English and Bulgarian. Every function takes the words and answers None unless all of them fit."""
import datetime as dt
import re

ONES = {w: n for n, ws in enumerate((
    "zero oh нула", "one един една едно", "two два две", "three три", "four четири", "five пет", "six шест", "seven седем", "eight осем", "nine девет",
    "ten десет", "eleven единадесет единайсет", "twelve дванадесет дванайсет", "thirteen тринадесет тринайсет", "fourteen четиринадесет четиринайсет",
    "fifteen петнадесет петнайсет", "sixteen шестнадесет шестнайсет", "seventeen седемнадесет седемнайсет", "eighteen осемнадесет осемнайсет",
    "nineteen деветнадесет деветнайсет")) for w in ws.split()}
TENS = {w: 10 * n for n, ws in enumerate((
    "twenty двадесет двайсет", "thirty тридесет трийсет", "forty fourty четиридесет четирийсет", "fifty петдесет", "sixty шестдесет шейсет",
    "seventy седемдесет", "eighty осемдесет", "ninety деветдесет"), 2) for w in ws.split()}
WEEKDAYS = {w: n for n, ws in enumerate((
    "monday понеделник", "tuesday вторник", "wednesday сряда", "thursday четвъртък", "friday петък", "saturday събота", "sunday неделя")) for w in ws.split()}
MONTHS = {w: n for n, ws in enumerate((
    "january януари", "february февруари", "march март", "april април", "may май", "june юни", "july юли", "august август", "september септември",
    "october октомври", "november ноември", "december декември"), 1) for w in ws.split()}
UNITS = {w: n for n, ws in ((1, "s sec secs second seconds сек секунда секунди"), (60, "m min mins minute minutes мин минута минути"),
                            (3600, "h hr hrs hour hours ч час часа часове")) for w in ws.split()}
AND = ("and", "и")


def number(w):
    """0 to 100."""
    w = " ".join(w).replace("-", " ").split()
    if len(w) == 1 and re.fullmatch(r"\d{1,3}", w[0], re.ASCII):
        return int(w[0]) if int(w[0]) <= 100 else None
    if w in (["hundred"], ["a", "hundred"], ["one", "hundred"], ["сто"]):
        return 100
    if len(w) == 3 and w[1] == "и":
        w = [w[0], w[2]]
    if len(w) == 1:
        return ONES.get(w[0], TENS.get(w[0]))
    if len(w) == 2 and w[0] in TENS and 1 <= ONES.get(w[1], 0) <= 9:
        return TENS[w[0]] + ONES[w[1]]


def percent(w):
    w = list(w)
    if w and w[-1].endswith("%"):
        w[-1] = w[-1][:-1]
        w = w if w[-1] else w[:-1]
    elif w[-1:] and w[-1] in ("percent", "процента", "процент"):
        w = w[:-1]
    elif w[-2:] in (["per", "cent"], ["на", "сто"]):
        w = w[:-2]
    return {"half": 50, "половина": 50, "max": 100, "maximum": 100, "full": 100, "максимум": 100, "minimum": 0, "минимум": 0}.get(" ".join(w), number(w))


def duration(w):
    """Seconds."""
    w = " ".join(w).replace("-", " ")
    w = re.sub(r"(?<=\d)(?=[a-zа-я])|(?<=[a-zа-я])(?=\d)", " ", w).split()
    for words, s in ((("half an hour", "a half hour", "half hour", "половин час", "половинка час"), 1800), (("quarter of an hour", "a quarter of an hour", "четвърт час"), 900),
                     (("half a minute", "половин минута"), 30), (("a minute and a half", "минута и половина"), 90), (("an hour and a half", "час и половина"), 5400)):
        if " ".join(w) in words:
            return s
    total, last = 0, 1 << 30
    while w:
        if total and w[0] in AND:
            w = w[1:]
        for n in range(min(4, len(w) - 1), -1, -1):
            if n + 1 > len(w) or w[n] not in UNITS:
                continue
            much = (1 if w[:n] in ([], ["a"], ["an"]) else number(w[:n]))
            if much is None and w[n - 3:n] == ["and", "a", "half"] and n > 3 and (h := number(w[:n - 3])) is not None:
                much = h + 0.5
            if much is None and w[n - 2:n] == ["и", "половина"] and n > 2 and (h := number(w[:n - 2])) is not None:
                much = h + 0.5
            if much is not None and (n or w[0] in ("час", "минута")) and UNITS[w[n]] < last:
                total, last, w = total + much * UNITS[w[n]], UNITS[w[n]], w[n + 1:]
                if w in (["и", "половина"], ["and", "a", "half"]):
                    return int(total + last / 2) if last > 1 else None
                break
        else:
            return None
    return int(total) or None


def clock(w):
    """(hour, minute, sure): sure when it can only be meant as the 24 hour clock or says am or pm."""
    w = " ".join(w).replace("-", " ").split()
    if " ".join(w) in ("noon", "midday", "обяд", "обед"):
        return 12, 0, True
    if " ".join(w) in ("midnight", "полунощ"):
        return 0, 0, True
    if len(w) > 1 and w[-1] in ("o'clock", "oclock", "часа", "ч", "h"):
        w = w[:-1]
    if len(w) == 1 and (m := re.fullmatch(r"(\d{1,2})(?:[:.](\d\d))?(am|pm|ч|h)?|(\d?\d)(\d\d)", w[0], re.ASCII)):
        h, mi, half = int(m[1] or m[4]), int(m[2] or m[5] or 0), m[3]
        if half in ("am", "pm"):
            if not 1 <= h <= 12:
                return None
            h = h % 12 + 12 * (half == "pm")
        return good(h, mi, half in ("am", "pm") or w[0][0] == "0" or h > 12)
    if (h := number(w)) is not None and h < 24:
        return good(h, 0)
    for n, x in enumerate(w):
        a, b = w[:n], w[n + 1:]
        if x in ("past", "to"):
            a = a[:-1] if a[-1:] in (["minutes"], ["minute"]) else a[1:] if a[:1] == ["a"] else a
            mi, h = {"half": 30, "quarter": 15}.get(" ".join(a), number(a)), number(b)
            if h is None or not mi or not 1 <= h <= 12 or not mi < 60 or x == "to" and a == ["half"]:
                return None
            return good(h, mi) if x == "past" else good(h - 1 or 12, 60 - mi)
        if x == "и" and a and b:
            a = a[:-1] if a[-1] in ("часа", "ч", "час") else a
            b = b[:-1] if b[-1] in ("минути", "минута", "мин") else b
            h, mi = number(a), {"половина": 30, "четвърт": 15}.get(" ".join(b), number(b))
            if h is not None and mi is not None and h < 24 and mi < 60 and len(a) + len(b) > 1:
                return good(h, mi)
        if x == "без" and a and b:
            b = b[:-1] if b[-1] in ("минути", "мин") else b
            h, mi = number(a[:-1] if a[-1] == "часа" else a), {"четвърт": 15}.get(" ".join(b), number(b))
            return good((h - 1) or 12, 60 - mi) if h and h < 25 and mi and mi < 60 else None
    for n in range(1, len(w)):  # seven thirty, seven oh five
        h, rest = number(w[:n]), w[n:]
        mi = number(rest[1:]) if rest[0] == "oh" and len(rest) > 1 else number(rest)
        if h is not None and h < 24 and mi is not None and mi < 60 and (mi >= 10 or rest[0] == "oh" and len(rest) > 1):
            return good(h, mi)


def good(h, m, sure=False):
    return (h, m, sure or h > 12 or h == 0) if h < 24 and m < 60 else None


PARTS = {"am": "am|a.m|in the morning|сутринта|сутрин|преди обяд", "pm": "pm|p.m|in the afternoon|следобед|след обяд|следобяд",
         "eve": "in the evening|вечерта|вечер", "night": "at night|през нощта|нощта|in the night"}
PARTS = {tuple(x.split()): k for k, v in PARTS.items() for x in v.split("|")}
WORK, END, ALL = [0, 1, 2, 3, 4], [5, 6], [0, 1, 2, 3, 4, 5, 6]
DAYS = [({"plus": 0}, "today|днес"), ({"plus": 1}, "tomorrow|утре"), ({"plus": 2}, "the day after tomorrow|day after tomorrow|вдругиден|в други ден|други ден"),
        ({"plus": 0, "part": "eve"}, "tonight|this evening|довечера|тази вечер"), ({"plus": 0, "part": "am"}, "this morning|тази сутрин"),
        ({"plus": 0, "part": "pm"}, "this afternoon|днес следобед"),
        ({"plus": 1, "part": "am"}, "tomorrow morning|утре сутрин|утре сутринта"), ({"plus": 1, "part": "eve"}, "tomorrow evening|tomorrow night|утре вечер|утре вечерта"),
        ({"plus": 1, "part": "pm"}, "tomorrow afternoon|утре следобед"),
        ({"days": ALL}, "every day|each day|daily|everyday|всеки ден|ежедневно"), ({"days": ALL, "part": "am"}, "every morning|всяка сутрин"),
        ({"days": ALL, "part": "eve"}, "every evening|every night|всяка вечер"),
        ({"days": WORK}, "weekdays|on weekdays|every weekday|on workdays|workdays|every workday|делнични дни|в делнични дни|в делничните дни|през делничните дни|делничните дни|всеки делничен ден|всеки работен ден|в работни дни|през работните дни"),
        ({"days": END}, "weekends|on weekends|every weekend|всеки уикенд|през уикендите")]
DAYS = {tuple(x.split()): v for v, xs in DAYS for x in xs.split("|")}


def day(w, today):
    """{"plus": days from today} or {"days": [weekdays]}, with "part" for the time of day."""
    w = list(w)
    if tuple(w) in DAYS:
        return DAYS[tuple(w)]
    each = w[:1] in (["every"], ["each"], ["всеки"], ["всяка"], ["всяко"])
    rest = w[1:] if each or w[:1] in (["on"], ["в"], ["във"], ["на"], ["from"], ["от"]) else w
    if not rest:
        return None
    if len(rest) == 1 and rest[0].endswith("s") and rest[0][:-1] in WEEKDAYS:
        return {"days": [WEEKDAYS[rest[0][:-1]]]}
    if len(rest) == 3 and rest[1] in ("to", "till", "until", "through", "до") and rest[0] in WEEKDAYS and rest[2] in WEEKDAYS:
        a, b = WEEKDAYS[rest[0]], WEEKDAYS[rest[2]]
        return {"days": sorted((a + n) % 7 for n in range((b - a) % 7 + 1))}
    found = [WEEKDAYS.get(x) for x in rest if x not in (*AND, "every", "всеки", "всяка")]
    if None not in found and found:
        if each or len(found) > 1:
            return {"days": sorted(set(found))} if each else None  # "on Monday and Friday": once or always?
        return {"plus": (found[0] - today.weekday()) % 7 or 7, "named": True}
    rest = [x for x in rest if x not in ("the", "of")]
    if not each and len(rest) == 2:  # 5 February, February 5th
        for d, m in (rest, rest[::-1]):
            d = re.sub(r"(?<=\d)(st|nd|rd|th|ти|ви|ри|ми)$", "", d)
            n = number([d])
            if m in MONTHS and n:
                for year in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4):
                    try:
                        plus = (dt.date(year, MONTHS[m], n) - today).days
                    except ValueError:
                        continue
                    if plus >= 0:
                        return {"plus": plus}
    return None


def when(w, today):
    """{"in": seconds} or {"time": (h, m), "sure": ..., "plus" or "days": ...}."""
    w = list(w)
    if w[:1] in (["in"], ["след"]) and (s := duration(w[1:])):
        return {"in": s}
    if w[-2:] == ["from", "now"] and (s := duration(w[:-2])):
        return {"in": s}
    out = {}
    again = True
    while again:
        again = False
        for n in range(min(7, len(w)), 0, -1):
            for piece, left in ((w[:n], w[n:]), (w[-n:], w[:-n])):
                if "part" not in out and tuple(piece) in PARTS:
                    found = {"part": PARTS[tuple(piece)]}
                elif "plus" in out or "days" in out or not (found := day(piece, today)) or "part" in out and "part" in found:
                    continue
                out.update(found)
                w, again = left, True
                break
            if again:
                break
    if w[:1] in (["at"], ["for"], ["в"], ["във"], ["за"], ["by"], ["към"], ["от"], ["на"]):
        w = w[1:]
    c = clock(w) if w else None
    if not c:
        return None
    h, m, sure = c
    part = out.pop("part", None)
    if part and not (sure and h > 12):
        if part == "am":
            if h > 11 or h == 0 and w != ["midnight"]:
                return None
        elif part == "pm":
            if h != 12 and not 1 <= h <= 7:
                return None
            h = 12 if h == 12 else h + 12
        elif h == 12 or h == 0 or h < 5:  # 12 at night is the beginning of the next day
            if part == "eve" and h not in (0, 12) and out.get("plus") != 0:
                return None
            h %= 12
            if "plus" in out:
                out["plus"] += 1
        elif h < 12 and (part == "eve" or h >= 6):
            h += 12
    elif part == "am":
        return None
    return {"time": (h, m), "sure": bool(sure or part), **out}


def moment(w, now, daytime=False):
    """The next such moment after now, or None if it is over. daytime: 5 may also mean 17:00, as in a reminder."""
    if "in" in w:
        return now + dt.timedelta(seconds=w["in"])
    h, m = w["time"]
    def at(plus, h):
        return dt.datetime.combine(now.date() + dt.timedelta(plus), dt.time(h, m))
    later = not w["sure"] and h < 12
    if "plus" in w:
        if later and h < 7 and daytime:
            h += 12
        t = at(w["plus"], h)
        if t <= now and later and h < 12:
            t = at(w["plus"], h + 12)
        return t if t > now else None
    if daytime and later:
        for t in (at(0, h), at(0, h + 12), at(1, h), at(1, h + 12)):
            if t > now and t.hour >= 7:
                return t
    t = at(0, h)
    return t if t > now else at(1, h)
