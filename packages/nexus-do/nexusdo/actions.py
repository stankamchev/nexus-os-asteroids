# SPDX-License-Identifier: MIT
"""What can be done, and the sentence said about it. Programs get their arguments as a list, never through a shell."""
import configparser
import datetime as dt
import functools
import glob
import json
import os
import re
import shutil
import signal
import subprocess
from time import sleep

from . import phrases, words

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
BG_DAYS = ["понеделник", "вторник", "сряда", "четвъртък", "петък", "събота", "неделя"]
BG_MONTHS = ["януари", "февруари", "март", "април", "май", "юни", "юли", "август", "септември", "октомври", "ноември", "декември"]
SLOW = {"data": 45, "hotspot": 35, "airplane": 20, "location": 20, "bluetooth": 15}


class Sorry(Exception):
    """A plain sentence instead of an answer."""


def run(*cmd, timeout=8, quiet=False):
    """Output of a program, or Sorry. Ended with everything it started when it takes too long."""
    out = subprocess.DEVNULL if quiet else subprocess.PIPE
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, text=True, errors="replace", start_new_session=True)
    except OSError:
        raise Sorry("missing", cmd[0]) from None
    try:
        text, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        raise Sorry("slow", cmd[0]) from None
    if p.returncode:
        raise Sorry("failed", cmd[0], (err or "").strip().splitlines()[-1:])
    return text or ""


def asked(*cmd, **kw):
    try:
        return json.loads(run(*cmd, **kw))
    except ValueError:
        raise Sorry("failed", cmd[0], []) from None


def excuse(e, lang):
    """The sentence for a Sorry."""
    if len(e.args) == 1:
        return e.args[0]
    why, name, *more = e.args
    if why == "missing":
        return {"en": f"{name} is not installed.", "bg": f"{name} не е инсталиран."}[lang]
    if why == "slow":
        return {"en": "That took too long, so I stopped it.", "bg": "Отне твърде дълго и го спрях."}[lang]
    text = more[0][0].split(": ", 1)[-1] if more and more[0] else ""
    if text and lang == "en" and name in ("nexus-alarm", "nexus-charge"):  # these speak in sentences
        return text
    return {"en": "That did not work.", "bg": "Не се получи."}[lang]


def both(lang, en, bg):
    return en if lang == "en" else bg


# -- telling the time
def spoken(t, now, lang):
    days = (t.date() - now.date()).days
    at = t.strftime("%H:%M")
    if lang == "en":
        day = {0: "", 1: "tomorrow "}.get(days, t.strftime("%A ") if days < 7 else f"{t.day} {t:%B} ")
        return f"{day}at {at}"
    day = {0: "", 1: "утре "}.get(days, ("във " if t.weekday() in (1,) else "в ") + BG_DAYS[t.weekday()] + " " if days < 7 else f"на {t.day} {BG_MONTHS[t.month - 1]} ")
    return f"{day}в {at}"


def spoken_days(days, lang):
    if len(days) == 7:
        return both(lang, "every day", "всеки ден")
    if days == words.WORK:
        return both(lang, "on weekdays", "в делничните дни")
    names = [dt.date(2024, 1, 1 + d).strftime("%A") if lang == "en" else BG_DAYS[d] for d in days]
    return both(lang, "every ", "всеки път в ") + ", ".join(names)


def spoken_span(s, lang):
    s = int(s)
    out = []
    for n, en, one, many in ((s // 3600, "hour", "час", "часа"), (s % 3600 // 60, "minute", "минута", "минути"), (s % 60 if s < 3600 else 0, "second", "секунда", "секунди")):
        if n:
            out.append(f"{n} {en}{'s' * (n != 1)}" if lang == "en" else f"{n} {one if n == 1 else many}")
    return both(lang, " and ", " и ").join(out) or both(lang, "less than a minute", "под минута")


# -- the actions: f(lang, now, **arguments) -> sentence
def toggle(lang, now, name, on):
    want = "on" if on else "off"
    try:
        run("nexus-toggle", name, want, timeout=SLOW.get(name, 8))
    except Sorry as e:
        if e.args[0] != "failed":
            raise
        try:  # some switches end with an error and have switched all the same
            if f"{name}={want}" not in run("nexus-state").splitlines():
                raise Sorry
        except Sorry:
            raise e from None
    _, en, bg, end = phrases.TOGGLES[name]
    return both(lang, f"{en} is {want}.", f"{bg} е {('включ' if on else 'изключ') + end}.")


def volume(lang, now, pct=None, by=None, tell=False):
    sink = "@DEFAULT_AUDIO_SINK@"
    if pct is not None:
        run("wpctl", "set-volume", sink, f"{pct}%")
    elif by:
        run("wpctl", "set-volume", "-l", "1", sink, f"{abs(by)}%{'+' if by > 0 else '-'}")
    if by and by > 0 or pct:
        run("wpctl", "set-mute", sink, "0")
    m = re.search(r"Volume: ([\d.]+)( \[MUTED\])?", run("wpctl", "get-volume", sink))
    if not m:
        raise Sorry("failed", "wpctl", [])
    n = round(float(m[1]) * 100)
    return both(lang, f"The volume is {n}%.", f"Звукът е на {n}%.") if not m[2] else both(lang, f"The volume is {n}%, and the sound is off.", f"Звукът е на {n}% и е изключен.")


def brightness(lang, now, pct=None, by=None):
    if by:
        line = run("brightnessctl", "-m", "-c", "backlight").split(",")
        try:
            pct = int(line[3].rstrip("%")) + by
        except (ValueError, IndexError):
            raise Sorry("failed", "brightnessctl", []) from None
    pct = max(1, min(100, pct))  # 0 would leave the owner in the dark
    run("brightnessctl", "-q", "-c", "backlight", "set", f"{pct}%")
    return both(lang, f"The brightness is {pct}%.", f"Яркостта е {pct}%.")


def timeout(lang, now, dur):
    if not 15 <= dur <= 3600:
        raise Sorry(both(lang, "The screen can stay on for 15 seconds to an hour.", "Екранът може да свети от 15 секунди до един час."))
    run("nexus-toggle", "timeout", str(int(dur)))
    return both(lang, f"The screen goes off after {spoken_span(dur, lang)}.", f"Екранът ще се изключва след {spoken_span(dur, lang)}.")


def over(lang):
    return Sorry(both(lang, "That time is already over.", "Този час вече мина."))


def alarm(lang, now, when, text=""):
    if "in" in when:
        t = now + dt.timedelta(seconds=when["in"])
        if when["in"] < 3600:  # to the second
            run("nexus-alarm", "timer", str(int(when["in"])), f"--name={text}")
            return both(lang, f"I will wake you in {spoken_span(when['in'], lang)}, at {t:%H:%M}.", f"Ще те събудя след {spoken_span(when['in'], lang)}, в {t:%H:%M}.")
        if when["in"] > 7 * 86400:
            raise over(lang)
        when = {"time": (t.hour, t.minute), "sure": True, "plus": (t.date() - now.date()).days}
    name = [f"--name={text}"] if text else []
    if "days" in when:
        at = "%02d:%02d" % when["time"]
        run("nexus-alarm", "add", at, "--days", ",".join(DAY_NAMES[d] for d in when["days"]), *name)
        return both(lang, f"Alarm set for {at} {spoken_days(when['days'], lang)}.", f"Алармата е за {at} {spoken_days(when['days'], lang)}.")
    t = words.moment(when, now)
    if not t:
        raise over(lang)
    run("nexus-alarm", "add", f"{t:%H:%M}", *(["--date", f"{t:%Y-%m-%d}"] if (t.date() - now.date()).days > 1 or "plus" in when else []), *name)
    return both(lang, f"Alarm set for {spoken(t, now, lang).replace('at ', '', 1) if t.date() == now.date() else spoken(t, now, lang)}.", f"Алармата е {spoken(t, now, lang)}.")


def timer(lang, now, dur, text=""):
    if dur > 7 * 86400:
        raise Sorry(both(lang, "A timer can run for 7 days at most.", "Таймерът може да е най-много 7 дни."))
    run("nexus-alarm", "timer", str(int(dur)), *([f"--name={text}"] if text else []))
    return both(lang, f"Timer set for {spoken_span(dur, lang)}.", f"Таймерът е за {spoken_span(dur, lang)}.")


def remind(lang, now, when, text):
    if "days" in when:
        raise Sorry(both(lang, "A reminder comes only once. For every day, set an alarm with a name.", "Напомнянето е само веднъж. За всеки ден сложи аларма с име."))
    t = words.moment(when, now, daytime=True)
    if not t:
        raise over(lang)
    if t.second or t.microsecond:  # whole minutes, and never too early
        t = t.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    run("nexus-alarm", "remind", f"--at={t:%Y-%m-%d %H:%M}", "--", text)
    return both(lang, f"I will remind you {spoken(t, now, lang)}: {text}", f"Ще ти напомня {spoken(t, now, lang)}: {text}")


def ring(lang, now, do, dur=None):
    if do == "stop":
        run("nexus-alarm", "stop")
        return both(lang, "Stopped.", "Спряно.")
    minutes = max(1, round((dur or 600) / 60))
    run("nexus-alarm", "snooze", str(minutes))
    return both(lang, f"Again in {spoken_span(minutes * 60, lang)}.", f"Пак след {spoken_span(minutes * 60, lang)}.")


def label(i, now, lang):
    if i["next"] and (i["kind"] == "timer" or not i["days"]):
        s = spoken(dt.datetime.fromtimestamp(i["next"]), now, lang)
        return (s.split(" ", 1)[1] if s.startswith(("at ", "в ")) and s.count(" ") == 1 else s) + (f" ({i['name']})" if i["name"] else "")
    return i["time"] + (" " + spoken_days([DAY_NAMES.index(d) for d in i["days"]], lang) if i["days"] else "") + (f" ({i['name']})" if i["name"] else "")


def chosen(lang, now, kind="alarm", when=None, all=False, on=None):
    """The ones that are meant, or Sorry when that is not clear."""
    found = [i for i in asked("nexus-alarm", "list", "--json") if i["kind"] == kind and (on is None or i["on"] is on)]
    none = Sorry(both(lang, f"There is no such {kind}.", "Няма такава аларма." if kind == "alarm" else "Няма такъв таймер."))
    if when:
        if "time" not in when:
            raise none
        h, m = when["time"]
        times = {f"{h:02}:{m:02}"} | ({f"{h + 12:02}:{m:02}"} if not when["sure"] and h < 12 else set())
        found = [i for i in found if i["time"] in times and ("days" not in when or sorted(DAY_NAMES.index(d) for d in i["days"]) == sorted(when["days"]))
                 and ("plus" not in when or i["next"] and dt.date.fromtimestamp(i["next"]) == now.date() + dt.timedelta(when["plus"]))]
        found = [i for i in found if i["time"] == f"{h:02}:{m:02}"] or found
    if not found:
        raise none
    if len(found) > 1 and not all:
        raise Sorry(both(lang, "Which one? ", "Коя точно? " if kind == "alarm" else "Кой точно? ") + ", ".join(label(i, now, lang) for i in found[:6]) + ".")
    return found


def forget(lang, now, kind="alarm", when=None, all=False, ids=None):
    """With ids it is the approved order: exactly those the owner was asked about."""
    ids = ids or [i["id"] for i in chosen(lang, now, kind, when, all)]
    removed, err = 0, None
    for n in ids:
        try:
            run("nexus-alarm", "remove", str(n))
            removed += 1
        except Sorry as e:
            err = err or e
    if not removed and err:
        raise err
    if kind == "timer":
        return both(lang, "The timer is cancelled." if removed == 1 else "The timers are cancelled.", "Таймерът е спрян." if removed == 1 else "Таймерите са спрени.")
    return both(lang, "The alarm is deleted." if removed == 1 else f"{removed} alarms are deleted.", "Алармата е изтрита." if removed == 1 else f"{removed} аларми са изтрити.")


def rest(lang, now, on, when=None):
    if not on and not when:
        try:  # "turn off the alarm" while it rings
            return ring(lang, now, "stop")
        except Sorry as e:
            if e.args[0] != "failed":
                raise
    i = chosen(lang, now, "alarm", when, on=not on)[0]
    run("nexus-alarm", "on" if on else "off", str(i["id"]))
    return both(lang, f"The {i['time']} alarm is {'on' if on else 'off'}.", f"Алармата за {i['time']} е {'включена' if on else 'изключена'}.")


def alarms(lang, now, kind="alarm", next=False):
    found = sorted((i for i in asked("nexus-alarm", "list", "--json") if i["kind"] == kind and i["next"]), key=lambda i: i["next"])
    if kind == "timer":
        if not found:
            return both(lang, "No timer is running.", "Няма пуснат таймер.")
        left = spoken_span(max(0, found[0]["next"] - now.timestamp()), lang)
        return both(lang, f"{left} left.", f"Остава: {left}.")
    if not found:
        return both(lang, "No alarm is set.", "Няма зададена аларма.")
    if next or len(found) == 1:
        t = dt.datetime.fromtimestamp(found[0]["next"])
        return both(lang, f"The next alarm is {spoken(t, now, lang)}.", f"Следващата аларма е {spoken(t, now, lang)}.")
    return both(lang, "Alarms: ", "Аларми: ") + ", ".join(label(i, now, lang) for i in found[:8]) + "."


def battery(lang, now, what, week=False):
    if what == "use":
        u = asked("perfguard", "usage", "--json", *(["--week"] if week else []), timeout=15)
        rows = [r for r in u["rows"] if r["pct"] >= 1][:3]
        if not rows:
            return both(lang, "Nothing yet: the phone has been on the cable.", "Още нищо: телефонът беше на зарядното.")
        return both(lang, f"{u['pct']}% was used. Most went to ", f"Изразходвани са {u['pct']}%. Най-много: ") + ", ".join(f"{r['name']} ({r['pct']:.0f}%)" for r in rows) + "."
    try:
        b = asked("perfguard", "battery", "--json")["now"]
    except Sorry:
        b = plain_battery()
    if b.get("capacity") is None:
        raise Sorry("failed", "perfguard", [])
    busy = b.get("status") in ("Charging", "Full")
    if what == "heat":
        if b.get("temp") is None:
            raise Sorry("failed", "perfguard", [])
        return both(lang, f"The battery is at {b['temp']:.0f} °C.", f"Батерията е {b['temp']:.0f} °C.")
    full = both(lang, f"The battery is at {b['capacity']}%", f"Батерията е на {b['capacity']}%")
    if busy:
        return full + both(lang, " and charging.", " и се зарежда.")
    if b.get("eta_h"):
        left = spoken_span(round(b["eta_h"] * 4) * 900 or 900, lang)
        return full + both(lang, f", about {left} at the present pace.", f", още около {left} при сегашната употреба.")
    if what == "time":
        return full + both(lang, ". How long it lasts is not known yet.", ". Още не знам колко ще издържи.")
    return full + "."


def plain_battery():
    for d in glob.glob(os.environ.get("NEXUS_DO_POWER", "/sys/class/power_supply") + "/*"):
        def read(name):
            try:
                with open(f"{d}/{name}") as f:
                    return f.read().strip()
            except OSError:
                return ""
        if read("type") == "Battery" and read("capacity").isdigit():
            return {"capacity": int(read("capacity")), "status": read("status"), "temp": int(read("temp")) / 10 if read("temp").lstrip("-").isdigit() else None}
    return {}


def charge(lang, now, do, pct=None, on=None):
    if do == "limit":
        if not 80 <= pct <= 100 or pct % 5:
            raise Sorry(both(lang, "The limit can be 80, 85, 90, 95 or 100%.", "Ограничението може да е 80, 85, 90, 95 или 100%."))
        run("nexus-charge", "limit", str(pct))
        return both(lang, f"Charging stops at {pct}%.", f"Зареждането ще спира на {pct}%.")
    if do == "now":
        run("nexus-charge", "now")
        return both(lang, "It charges to 100% this time.", "Този път ще се зареди до 100%.")
    if do == "stop":
        run("nexus-charge", "now", "off")
        return both(lang, "It stops at the usual limit.", "Ще спре на обичайното ограничение.")
    if do == "auto":
        run("nexus-charge", "auto", "on" if on else "off")
        return both(lang, f"Smart charging is {'on' if on else 'off'}.", f"Умното зареждане е {'включено' if on else 'изключено'}.")
    s = asked("nexus-charge", "status", "--json")
    if not s.get("plugged"):
        return both(lang, "It is not charging.", "Не се зарежда.")
    if not s.get("full_at"):
        return both(lang, f"The battery is at {s['percent']}%. I cannot tell yet when it is full.", f"Батерията е на {s['percent']}%. Още не знам кога ще е заредена.")
    t = dt.datetime.fromtimestamp(s["full_at"])
    return both(lang, f"It will be charged {spoken(t, now, lang)}.", f"Ще е заредена {spoken(t, now, lang)}.")


def clear_view():
    """The agent's own screen must not lie over what is asked for. Without the screens running there is nothing to close."""
    try:
        run("nexus-ipc", "close", timeout=3)
    except Sorry:
        pass


def screenshot(lang, now):
    clear_view()
    sleep(0.4)
    run("nexus-key", "screenshot", timeout=10)
    return both(lang, "Screenshot saved.", "Снимката на екрана е запазена.")


def lock(lang, now):
    run("nexus-ipc", "lock")
    return both(lang, "Locked.", "Заключено.")


def storage(lang, now):
    d = shutil.disk_usage(os.path.expanduser("~"))
    free, size = d.free / 1e9, d.total / 1e9
    return both(lang, f"{free:.0f} GB of {size:.0f} GB are free.", f"Свободни са {free:.0f} от {size:.0f} GB.")


def time(lang, now):
    return both(lang, f"It is {now:%H:%M}.", f"Часът е {now:%H:%M}.")


def date(lang, now):
    return both(lang, f"Today is {now:%A}, {now.day} {now:%B} {now.year}.", f"Днес е {BG_DAYS[now.weekday()]}, {now.day} {BG_MONTHS[now.month - 1]} {now.year}.")


def restart(lang, now):
    run("systemctl", "reboot", timeout=20)
    return both(lang, "The phone restarts.", "Телефонът се рестартира.")


def poweroff(lang, now):
    run("systemctl", "poweroff", timeout=20)
    return both(lang, "The phone turns off.", "Телефонът се изключва.")


@functools.cache
def installed():
    """Programs with an icon on the home screen. A file in an earlier folder replaces one of the same name."""
    data = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    seen, out = set(), []
    for folder in data:
        for path in sorted(glob.glob(glob.escape(folder) + "/applications/**/*.desktop", recursive=True)):
            id = os.path.relpath(path, folder + "/applications").replace("/", "-")
            if id in seen:
                continue
            seen.add(id)
            c = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",), comment_prefixes=("#",))
            c.optionxform = str
            try:
                c.read(path, encoding="utf-8")
                e = c["Desktop Entry"]
            except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
                continue
            if e.get("Type", "Application") != "Application" or "true" in (e.get("NoDisplay", ""), e.get("Hidden", "")) or not e.get("Name") or e.get("TryExec") and not shutil.which(e["TryExec"]):
                continue
            out.append({"id": id, "path": path, "names": [v for k, v in e.items() if k in ("Name", "Name[bg]")]})
    return out


def open_app(lang, now, app):
    try:  # like the home screen: every program on a screen of its own
        run("hyprctl", "dispatch", "hl.dsp.focus({ workspace = 'emptynm' })", timeout=3)
    except Sorry:
        pass
    run("gio", "launch", app["path"], quiet=True)
    clear_view()
    return both(lang, f"Opening {app['names'][0]}.", f"Отварям {app['names'][0]}.")


ACTIONS = {"toggle": toggle, "volume": volume, "brightness": brightness, "timeout": timeout, "alarm": alarm, "timer": timer, "remind": remind, "ring": ring, "forget": forget,
           "rest": rest, "alarms": alarms, "battery": battery, "charge": charge, "screenshot": screenshot, "lock": lock, "storage": storage, "time": time, "date": date,
           "restart": restart, "poweroff": poweroff, "open": open_app}


def question(action, lang, now, args):
    """What the owner is asked first, and the exact order that is then carried out. None: nothing to ask."""
    if action == "restart":
        return both(lang, "Restart the phone?", "Да рестартирам ли телефона?"), args
    if action == "poweroff":
        return both(lang, "Turn the phone off? Alarms will not ring.", "Да изключа ли телефона? Алармите няма да звънят."), args
    if action == "toggle":
        ask = {("airplane", True): ("Turn on airplane mode? No calls, messages or internet until you turn it off.", "Да включа ли самолетния режим? Без обаждания, съобщения и интернет, докато не го изключиш."),
               ("data", False): ("Turn off mobile data? Without Wi-Fi there is no internet.", "Да изключа ли мобилния интернет? Без Wi-Fi няма да има интернет."),
               ("hotspot", True): ("Turn on the hotspot? Others can then use your internet, and the battery drains faster.", "Да включа ли горещата точка? Други ще могат да ползват интернета ти, а батерията ще пада по-бързо.")
               }.get((args["name"], args["on"]))
        return (both(lang, *ask), args) if ask else None
    if action == "forget" and args.get("kind") != "timer":
        found = chosen(lang, now, "alarm", args.get("when"), args.get("all", False))
        names = ", ".join(label(i, now, lang) for i in found[:8])
        return both(lang, f"Delete the alarm{'s' * (len(found) > 1)} {names}?", f"Да изтрия ли {'алармите' if len(found) > 1 else 'алармата'} {names}?"), {"ids": [i["id"] for i in found]}
    return None
