"""The real command, with stand-ins for every program it may start."""
import datetime as dt
import json
import os
import subprocess
import sys
import time

import pytest

from nexusdo import actions, cli, phrases, words
from nexusdo.understand import understand

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STANDIN = f"""#!{sys.executable} -I
import json, os, sys, time
t = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0])))
name = os.path.basename(sys.argv[0])
with open(t + "/calls", "a") as f:
    f.write(json.dumps([name, *sys.argv[1:]]) + "\\n")
p = f"{{t}}/say-{{name}}"
if os.path.exists(p):
    r = json.load(open(p))
    print(r.get("out", "")); print(r.get("err", ""), file=sys.stderr)
    time.sleep(r.get("wait", 0)); sys.exit(r.get("code", 0))
"""
TOOLS = ["nexus-toggle", "nexus-state", "nexus-alarm", "nexus-charge", "nexus-key", "nexus-ipc", "perfguard", "wpctl", "brightnessctl", "systemctl", "gio", "hyprctl"]


class Phone:
    def __init__(self, t):
        self.t = t
        for d in ("bin", "run", "home", "data/applications", "power/bat"):
            os.makedirs(t / d)
        for n in TOOLS:
            (t / "bin" / n).write_text(STANDIN)
            (t / "bin" / n).chmod(0o755)
        self.app("brave", "Brave")
        self.app("evil", "Evil; reboot")
        self.app("hidden", "Secret", "NoDisplay=true\n")
        self.env = {"PATH": f"{t}/bin", "HOME": f"{t}/home", "XDG_RUNTIME_DIR": f"{t}/run", "XDG_DATA_HOME": f"{t}/none", "XDG_DATA_DIRS": f"{t}/data", "NEXUS_DO_POWER": f"{t}/power", "LC_ALL": "C.UTF-8"}

    def app(self, id, name, more=""):
        (self.t / "data/applications" / f"{id}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=true\n{more}")

    def say(self, name, out="", **kw):
        (self.t / f"say-{name}").write_text(json.dumps({"out": out if isinstance(out, str) else json.dumps(out), **kw}))

    def do(self, *args):
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path[:0] = [{HERE!r}]; from nexusdo.cli import main; main()", *args], env=self.env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and r.stderr == "", r.stderr
        assert r.stdout.count("\n") == 1
        return json.loads(r.stdout)

    def calls(self):
        try:
            c = [json.loads(x) for x in (self.t / "calls").read_text().splitlines()]
        except FileNotFoundError:
            c = []
        (self.t / "calls").write_text("")
        return c


@pytest.fixture
def p(tmp_path):
    return Phone(tmp_path)


def alarm(id, at, days=(), on=True, kind="alarm", name="", hours=5):
    return {"id": id, "kind": kind, "time": at, "days": list(days), "date": None, "name": name, "on": on, "next": int(time.time() + hours * 3600) if on else None}


def test_switch(p):
    assert p.do("turn on bluetooth") == {"kind": "done", "say": "Bluetooth is on."}
    assert p.do("изключи", "фенера") == {"kind": "done", "say": "Фенерът е изключен."}
    assert p.calls() == [["nexus-toggle", "bluetooth", "on"], ["nexus-toggle", "torch", "off"]]


def test_switch_that_complains_but_works(p):
    p.say("nexus-toggle", code=1)
    p.say("nexus-state", "wifi=on\nairplane=off\n")
    assert p.do("turn off airplane mode")["say"] == "Airplane mode is off."
    assert p.do("turn off wifi") == {"kind": "error", "say": "That did not work."}


def test_to_the_agent(p):
    for text in ("write me a poem", "Should I turn on bluetooth?", "--help me", "$(touch /tmp/x)"):
        assert p.do(text) == {"kind": "agent", "say": "", "text": text}
    assert p.calls() == []
    assert p.do("")["kind"] == "error"


@pytest.mark.parametrize("text, program", [("restart the phone", ["systemctl", "reboot"]), ("изключи телефона", ["systemctl", "poweroff"]), ("turn on airplane mode", ["nexus-toggle", "airplane", "on"]),
                                           ("изключи мобилните данни", ["nexus-toggle", "data", "off"]), ("turn on the hotspot", ["nexus-toggle", "hotspot", "on"])])
def test_asks_first(p, text, program):
    r = p.do(text)
    assert r["kind"] == "ask" and r["say"].endswith((".", "?")) and p.calls() == []
    assert p.do("--approve", r["token"])["kind"] == "done"
    assert p.calls() == [program]
    assert p.do("--approve", r["token"])["kind"] == "error" and p.calls() == []  # once


def test_the_opposite_is_not_asked(p):
    for text in ("turn off airplane mode", "turn on mobile data", "turn off the hotspot"):
        assert p.do(text)["kind"] == "done"


def test_tokens(p):
    one, two = p.do("restart")["token"], p.do("turn off the phone")["token"]
    files = os.listdir(p.t / "run/nexus-do")
    assert sorted(files) == sorted([one, two])
    assert (p.t / "run/nexus-do").stat().st_mode & 0o777 == 0o700 and (p.t / "run/nexus-do" / one).stat().st_mode & 0o777 == 0o600
    # nothing can be added to an approval, and no other file be named
    (p.t / "run" / ("a" * 32)).write_text("{}")
    for bad in (["--approve"], ["--approve", one, "poweroff"], ["--approve", "../" + "a" * 32], ["--approve", "b" * 32], ["--approve", ""], ["--approve", one + "\n"]):
        assert p.do(*bad)["kind"] == "error"
    assert p.calls() == []
    f = p.t / "run/nexus-do" / one
    d = json.loads(f.read_text())
    f.write_text(json.dumps({**d, "until": d["until"] - 121}))  # two minutes later
    assert p.do("--approve", one) == {"kind": "error", "say": "That question is no longer open. Please ask again."}
    assert p.calls() == []
    f = p.t / "run/nexus-do" / two
    d = json.loads(f.read_text())
    f.write_text(json.dumps({**d, "until": d["until"] + 9999}))  # from before a restart
    assert p.do("--approve", two)["kind"] == "error" and p.calls() == [] and os.listdir(p.t / "run/nexus-do") == []


def test_delete_an_alarm(p):
    p.say("nexus-alarm", [alarm(3, "07:30", name="Work"), alarm(4, "08:00"), alarm(5, "00:10", kind="timer")])
    r = p.do("delete the 7:30 alarm")
    assert r["kind"] == "ask" and "(Work)?" in r["say"]
    p.calls()
    p.say("nexus-alarm", [alarm(9, "07:30")])  # another one now: still the one that was asked about
    assert p.do("--approve", r["token"]) == {"kind": "done", "say": "The alarm is deleted."}
    assert p.calls() == [["nexus-alarm", "remove", "3"]]
    p.say("nexus-alarm", [alarm(3, "07:30"), alarm(4, "08:00")])
    assert p.do("delete the alarm")["say"].startswith("Which one? ")
    assert p.do("delete the 9:00 alarm") == {"kind": "error", "say": "There is no such alarm."}
    assert p.do("изтрий всички аларми")["kind"] == "ask"
    assert [c for c in p.calls() if "remove" in c] == []


def test_timer_and_switching_alarms(p):
    p.say("nexus-alarm", [alarm(5, "00:10", kind="timer", hours=0.5), alarm(6, "19:30", on=False)])
    assert p.do("cancel the timer") == {"kind": "done", "say": "The timer is cancelled."}
    assert p.do("turn on the 7:30 alarm")["say"] == "The 19:30 alarm is on."
    assert p.do("how much time is left on the timer?")["say"] .startswith(("30 minutes left", "29 minutes and 5"))
    assert ["nexus-alarm", "remove", "5"] in (c := p.calls()) and ["nexus-alarm", "on", "6"] in c


def test_alarm_orders(p):
    assert p.do("set an alarm for 6:45 every weekday")["say"] == "Alarm set for 06:45 on weekdays."
    assert p.do("събуди ме утре в 7")["say"] == "Алармата е утре в 07:00."
    assert p.do("set a timer for 10 minutes for --json $(id)")["kind"] == "done"
    assert p.do("remind me in 2 hours to -x; rm -rf ~")["kind"] == "done"
    tomorrow = (dt.date.today() + dt.timedelta(1)).isoformat()
    c = p.calls()
    assert c[:3] == [["nexus-alarm", "add", "06:45", "--days", "mon,tue,wed,thu,fri"], ["nexus-alarm", "add", "07:00", "--date", tomorrow], ["nexus-alarm", "timer", "600", "--name=--json $(id)"]]
    assert c[3][:2] == ["nexus-alarm", "remind"] and c[3][3:] == ["--", "-x; rm -rf ~"]
    p.say("nexus-alarm", err="nexus-alarm: That time is already over.", code=1)
    assert p.do("set an alarm for 7") == {"kind": "error", "say": "That time is already over."}
    assert p.do("аларма за 7") == {"kind": "error", "say": "Не се получи."}


def test_volume_and_brightness(p):
    p.say("wpctl", "Volume: 0.45")
    assert p.do("louder")["say"] == "The volume is 45%."
    assert ["wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@", "10%+"] in p.calls()
    p.say("brightnessctl", "panel0,backlight,300,10%,3000")
    assert p.do("dim the screen")["say"] == "The brightness is 1%."
    assert p.do("brightness 0")["say"] == "The brightness is 1%."
    assert p.calls()[-1] == ["brightnessctl", "-q", "-c", "backlight", "set", "1%"]
    assert p.do("screen timeout 5 seconds")["kind"] == "error"


def test_battery(p):
    p.say("perfguard", {"now": {"capacity": 76, "status": "Discharging", "eta_h": 9.3, "temp": 31.2}})
    assert p.do("how long will my battery last?")["say"] == "The battery is at 76%, about 9 hours and 15 minutes at the present pace."
    assert p.do("колко горещ е телефонът?")["say"] == "Батерията е 31 °C."
    p.say("perfguard", {"pct": 31, "rows": [{"name": "Screen and phone", "pct": 60.0}, {"name": "Brave", "pct": 30.4}, {"name": "x", "pct": 0.2}]})
    assert p.do("what used my battery today?")["say"] == "31% was used. Most went to Screen and phone (60%), Brave (30%)."
    os.unlink(p.t / "bin/perfguard")
    (p.t / "power/bat/type").write_text("Battery\n")
    (p.t / "power/bat/capacity").write_text("41\n")
    assert p.do("battery")["say"] == "The battery is at 41%."


def test_charging(p):
    assert p.do("limit charging to 85%")["say"] == "Charging stops at 85%."
    assert p.do("limit charging to 50%")["kind"] == p.do("limit charging to 83%")["kind"] == "error"
    assert p.calls() == [["nexus-charge", "limit", "85"]]
    p.say("nexus-charge", {"plugged": True, "percent": 70, "full_at": None})
    assert "70%" in p.do("when will it be full")["say"]
    os.unlink(p.t / "bin/nexus-charge")
    assert p.do("зареди докрай") == {"kind": "error", "say": "nexus-charge не е инсталиран."}


def test_programs(p):
    assert p.do("open brave") == {"kind": "done", "say": "Opening Brave."}
    assert p.calls()[-2:] == [["gio", "launch", f"{p.t}/data/applications/brave.desktop"], ["nexus-ipc", "close"]]
    for text in ("open secret", "open /bin/sh", "open https://brave.com", "open brave --incognito"):
        assert p.do(text)["kind"] == "agent"
    assert p.calls() == []
    p.do("open evil")
    assert p.calls()[-2] == ["gio", "launch", f"{p.t}/data/applications/evil.desktop"]
    (p.t / "data/applications/broken.desktop").write_bytes(b"\xff\xfe no section\n")
    assert p.do("open brave")["kind"] == "done"


def test_every_program_may_be_missing(p):
    for n in TOOLS:
        os.unlink(p.t / "bin" / n)
    for text in ("turn on wifi", "louder", "brightness 50%", "set an alarm for 7", "what used my battery today", "battery", "limit charging to 80%", "take a screenshot", "lock the phone", "open brave", "какви аларми имам", "cancel my alarm"):
        r = p.do(text)
        assert r["kind"] == "error" and len(r["say"]) > 5, text


def test_garbage_from_a_program(p):
    for out in ("", "[]", "null", "{", '{"now": 3}', "5"):
        p.say("perfguard", out)
        p.say("nexus-alarm", out)
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path[:0] = [{HERE!r}]; from nexusdo.cli import main; main()", "what used my battery today"], env=p.env, capture_output=True, text=True)
        assert r.returncode == 0 and json.loads(r.stdout)["kind"] in ("error", "done")


def test_time_limit(tmp_path, monkeypatch):
    f = tmp_path / "slow"
    f.write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {tmp_path}/child\nsleep 30\n")
    f.chmod(0o755)
    began = time.time()
    with pytest.raises(actions.Sorry) as e:
        actions.run(str(f), timeout=0.5)
    assert time.time() - began < 3 and actions.excuse(e.value, "en").startswith("That took too long")
    time.sleep(0.2)
    child = (tmp_path / "child").read_text().strip()
    assert not os.path.exists(f"/proc/{child}") or open(f"/proc/{child}/stat").read().split(") ")[1][0] == "Z"


def test_other_orders(p):
    for text, call in (("take a screenshot", ["nexus-key", "screenshot"]), ("заключи телефона", ["nexus-ipc", "lock"]), ("screen timeout 2 minutes", ["nexus-toggle", "timeout", "120"])):
        assert p.do(text)["kind"] == "done"
        # The agent's screen goes away first, or it would be all there is in the picture.
        assert p.calls() == ([["nexus-ipc", "close"]] if call[0] == "nexus-key" else []) + [call]
    assert "GB" in p.do("how much storage is left?")["say"]
    assert p.do("what time is it")["say"].startswith("It is ")
    assert p.do("коя дата е днес")["say"].startswith("Днес е ")


NOW = dt.datetime(2027, 1, 4, 15, 0)


@pytest.mark.parametrize("text, daytime, want", [
    ("at 7", False, "2027-01-05 07:00"), ("at 16:00", False, "2027-01-04 16:00"), ("at 5", True, "2027-01-04 17:00"), ("at 9", True, "2027-01-04 21:00"), ("at 2", True, "2027-01-05 14:00"),
    ("tomorrow at 5", True, "2027-01-05 17:00"), ("tomorrow at 9", True, "2027-01-05 09:00"), ("today at 5", False, "2027-01-04 17:00"), ("today at 14:00", False, None), ("05:00", True, "2027-01-05 05:00"),
    ("tonight at 1", False, "2027-01-05 01:00"), ("tonight at 12", False, "2027-01-05 00:00"), ("at midnight", True, "2027-01-05 00:00"), ("on monday at 7", False, "2027-01-11 07:00"), ("in 90 minutes", True, "2027-01-04 16:30"),
    ("29 february at 10", False, "2028-02-29 10:00"), ("утре вечер в 9", True, "2027-01-05 21:00"), ("в 3 следобед", True, "2027-01-05 15:00"), ("след час и половина", True, "2027-01-04 16:30")])
def test_which_moment(text, daytime, want):
    t = words.moment(words.when(text.split(), NOW.date()), NOW, daytime)
    assert (t and f"{t:%Y-%m-%d %H:%M}") == want


def test_every_switch_has_a_program_name():
    """The names nexus-toggle knows."""
    with open(os.path.dirname(HERE) + "/nexus-shell/bin/nexus-toggle") as f:
        import re
        known = {n for m in re.findall(r"(?m)^  ([a-z|]+)\)", f.read()) for n in m.split("|")}
    assert set(phrases.TOGGLES) == known
    for name, (ways, *_) in phrases.TOGGLES.items():
        for way in ways.split("|"):
            assert understand("turn on " + way, NOW.date())[2] == {"on": True, "name": name}


def test_actions_list(p):
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path[:0] = [{HERE!r}]; from nexusdo.cli import main; main()", "--actions"], env=p.env, capture_output=True, text=True)
    assert r.returncode == 0 and "turn on bluetooth" in r.stdout and "--approve" in r.stdout
    from nexusdo.guide import EXAMPLES
    assert {e[0] for e in EXAMPLES} == set(actions.ACTIONS)


def test_odd_input_never_breaks(p):
    import random
    r = random.Random(7)
    vocab = " ".join([x[0] for x in phrases.ENGLISH + phrases.BULGARIAN]).replace("(", " ").replace(")", " ").replace("|", " ").replace("[", " ").replace("]", " ").split() + ["7", "7:30", "50%", "and", "и", "\u0301", "\ud83d", "0", "-", "99999999999999999999", "٣", "²"]
    for _ in range(1500):
        understand(" ".join(r.choice(vocab) for _ in range(r.randint(1, 9))), NOW.date(), lambda: [{"names": ["Brave"], "id": "b"}])
    began = time.time()
    understand("remind me to " + "at 7 " * 2000, NOW.date())
    understand("remind me to " + "at 7 " * 13, NOW.date())
    assert time.time() - began < 1
