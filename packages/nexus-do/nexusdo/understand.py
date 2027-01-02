# SPDX-License-Identifier: MIT
"""From a sentence to an action, or None when it is not surely one."""
import difflib
import re
import unicodedata

from . import phrases, words

MOST = 40  # words


def clean(text):
    """The words as they are compared, and as they were said."""
    said, w = [], []
    for x in unicodedata.normalize("NFKC", text).replace("\u2019", "'").split():
        y = "".join(c for c in unicodedata.normalize("NFD", x.lower()) if c != "\u0300" and c != "\u0301")  # Bulgarian stress marks
        y = unicodedata.normalize("NFC", y).strip(".,!?;:\"'\u201e\u201c\u201d\u00ab\u00bb()\u2026-\u2013\u2014*")
        if y:
            said.append(x)
            w.append(y)
    return said, w


# -- patterns
def parse(pattern):
    """Nodes: a word, ["slot", name], or ["one", [choices], may_be_missing]."""
    parts = re.findall(r"[()\[\]|]|[^\s()\[\]|]+", pattern)

    def sequence(at):
        choices, now = [], []
        while at < len(parts) and parts[at] not in ")]":
            p = parts[at]
            if p in "([":
                inner, at = sequence(at + 1)
                now.append(["one", inner, p == "["])
            elif p == "|":
                choices.append(now)
                now = []
            elif p[0] == "{":
                now.append(["slot", p[1:-1]])
            else:
                now.append(p)
            at += 1
        return choices + [now], at
    return sequence(0)[0][0]


def fits(nodes, w, at, got, slots):
    """Every way the pattern covers all words from `at` on."""
    if not nodes:
        if at == len(w):
            yield got
        return
    node, rest = nodes[0], nodes[1:]
    if isinstance(node, str):
        if at < len(w) and w[at] == node:
            yield from fits(rest, w, at + 1, got, slots)
    elif node[0] == "one":
        for c in node[1]:
            yield from fits(c + rest, w, at, got, slots)
        if node[2]:
            yield from fits(rest, w, at, got, slots)
    else:
        name = node[1]
        ends = range(at + 1, len(w) + 1)
        for end in ends if name in ("text", "da") else reversed(ends):  # times as long as possible, free text as short
            value = slots[name](w, at, end)
            if value is not None:
                yield from fits(rest, w, end, {**got, name: value}, slots)


TOGGLE = {tuple(x.split()): k for k, v in phrases.TOGGLES.items() for x in v[0].split("|")}
TABLE = [(lang, parse(p.replace("PHONE", phrases.PHONE_EN)), action, args, p) for lang, t in (("en", phrases.ENGLISH), ("bg", phrases.BULGARIAN)) for p, action, args in t]
BEFORE = sorted(((tuple(x.split()), kind == "ask") for kind, v in phrases.BEFORE.items() for x in v.split("|")), key=lambda p: -len(p[0]))  # the longest first
AFTER = sorted((tuple(x.split()) for x in phrases.AFTER.split("|")), key=len, reverse=True)
# Asking about something changes nothing, so a question mark there is fine.
QUESTIONS = {"battery", "alarms", "storage", "time", "date"}
# These are never guessed from a misheard word.
EXACT = {"restart", "poweroff", "forget", "open", "alarm", "timer", "remind"}
ON_OFF = set(re.findall(r"[a-zа-я]+", " ".join((phrases.ON_BG, phrases.OFF_BG, "enable enabled activate disable disabled deactivate"))))
VOCABULARY = set(re.findall(r"[a-zа-я'-]{5,}", " ".join([p for *_, p in TABLE] + [v[0] for v in phrases.TOGGLES.values()])))


def find_app(w, apps):
    """Only programs that are installed, and only if one alone fits."""
    name = " ".join(w)
    name = phrases.APPS.get(name, name)
    plain = {}
    for a in apps:
        for n in a["names"]:
            plain.setdefault(" ".join(clean(n)[1]), a)
    if name in plain:
        return plain[name]
    for found in ({id(a): a for n, a in plain.items() if (" " + n + " ").startswith(" " + name + " ")},
                  {id(plain[n]): plain[n] for n in difflib.get_close_matches(name, plain, 3, 0.86)} if len(name) > 4 else {}):
        if len(found) == 1:
            return next(iter(found.values()))
    return None


def understand(text, today, apps=tuple):
    """(language, action, arguments) or None. apps lists the installed programs, and is only asked when needed."""
    said, w = clean(text)
    if not w or len(w) > MOST:
        return None
    polite, asked = False, text.rstrip(" \"'\u201c\u201d").endswith("?")
    first, last, again = 0, len(w), True
    while again:
        again = False
        for p, ask in BEFORE:
            if tuple(w[first:first + len(p)]) == p and first + len(p) < last:
                first, polite, again = first + len(p), polite or ask, True
                break
        for p in AFTER:
            if tuple(w[last - len(p):last]) == p and last - len(p) > first:
                last, again = last - len(p), True
                break
    # Politeness may also belong to the order itself, as in a reminder that ends with "thanks".
    for a, b in {(first, last): 1, (first, len(w)): 1, (0, len(w)): 1}:
        if r := lookup(said[a:b], w[a:b], today, apps):
            if asked and not polite and r[1] not in QUESTIONS and not (r[1] == "charge" and r[2]["do"] == "when") and not r[2].get("tell"):
                return None
            return r
    fixed = [correct(x) for x in w[first:last]]
    if fixed != w[first:last] and not (asked and not polite):
        r = lookup(said[first:last], fixed, today, tuple)
        if r and r[1] not in EXACT and "text" not in r[2]:
            return r
    return None


def correct(x):
    """One clear slip of the speech program. Words for on and off are never guessed: "включих" means it was done already."""
    if len(x) < 5 or x in VOCABULARY or x in KNOWN:
        return x
    near = sorted(((difflib.SequenceMatcher(None, x, v).ratio(), v) for v in VOCABULARY), reverse=True)[:2]
    return near[0][1] if near[0][0] >= 0.83 and near[0][0] - near[1][0] >= 0.06 and near[0][1] not in ON_OFF else x


KNOWN = {*words.ONES, *words.TENS, *words.WEEKDAYS, *words.MONTHS, *words.UNITS, "start", "store", "light", "lights", "power", "other", "after", "about", "never", "alarms"}


def lookup(said, w, today, apps):
    def whole(w, a, b):
        t = " ".join(said[a:b]).strip(" .,:;!?\"\u201e\u201c\u201d\u00ab\u00bb")
        return t[:1].upper() + t[1:] or None
    slots = {"toggle": lambda w, a, b: TOGGLE.get(tuple(w[a:b])),
             "when": lambda w, a, b: words.when(w[a:b], today) if b - a <= 12 else None,
             "dur": lambda w, a, b: words.duration(w[a:b]) if b - a <= 9 else None,
             "pct": lambda w, a, b: words.percent(w[a:b]) if b - a <= 5 else None,
             "app": lambda w, a, b: find_app(w[a:b], apps()) if b - a <= 6 else None,
             "text": whole,
             "da": lambda w, a, b: whole(w, a, b) if w[a] == "да" and b - a > 1 else None}
    for lang, nodes, action, args, _ in TABLE:
        for got in fits(nodes, w, 0, {}, slots):
            if "need" in args and not set(args["need"]) & set(w):
                continue
            args = {k: v for k, v in args.items() if k != "need"}
            if "word" in args:  # "turn (on|off) the 7 alarm"
                args = {"on": args["word"] not in w[:2]}
            if "toggle" in got:
                got["name"] = got.pop("toggle")
            if "da" in got:
                got["text"] = got.pop("da")
            if "by" in args and "pct" in got:
                args["by"] = args["by"] * got.pop("pct")
            elif args.get("by") in (1, -1):
                args["by"] *= 10
            return lang, action, {**args, **got}
    return None
