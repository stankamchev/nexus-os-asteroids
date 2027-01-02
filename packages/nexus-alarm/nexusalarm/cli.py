# SPDX-License-Identifier: MIT
"""nexus-alarm: alarms, timers and reminders from the command line."""
import argparse
import json
import socket
import subprocess
import sys
import time

from . import SOCKET


def ask(do, **kw):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(30)
    try:
        s.connect(SOCKET)
        s.sendall(json.dumps({"do": do, "with": kw}).encode() + b"\n")
        with s.makefile("r", encoding="utf-8") as f:
            r = json.loads(f.readline())
    except (OSError, ValueError):
        sys.exit("nexus-alarm: the alarm service does not answer")
    if "error" in r:
        sys.exit("nexus-alarm: " + r["error"])
    return r["ok"]


def moment(unix):
    if unix is None:
        return "off"
    days = round((time.mktime((*time.localtime(unix)[:3], 12, 0, 0, 0, 0, -1)) - time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))) / 86400)
    day = {0: "today", 1: "tomorrow"}.get(days) or time.strftime("%a %Y-%m-%d", time.localtime(unix))
    return f"{day} {time.strftime('%H:%M' if unix % 60 == 0 else '%H:%M:%S', time.localtime(unix))}"


def line(i):
    return f"{i['id']:>3}  {i['kind']:8}  {moment(i['next'])}" + (f"  ({','.join(i['days'])} {i['time']})" if i["days"] else "") + (f"  {i['name']}" if i["name"] else "")


def show(items, js=False):
    if js:
        print(json.dumps(items, ensure_ascii=False))
    else:
        print("\n".join(line(i) for i in items) or "nothing is set")


def missed():
    """At login: what was missed before anybody could be told. The screens may still be starting."""
    for text in ask("notices"):
        for _ in range(20):
            try:
                if subprocess.run(["notify-send", "-a", "Alarm clock", "-i", "alarm-symbolic", "--", text], capture_output=True, timeout=5).returncode == 0:
                    ask("seen", n=1)
                    break
            except subprocess.TimeoutExpired:
                pass
            except OSError as e:
                sys.exit(f"nexus-alarm: {e}")
            time.sleep(2)


def main():
    p = argparse.ArgumentParser(prog="nexus-alarm", description="Alarms, timers and reminders. They wake the phone from its sleep.")
    sub = p.add_subparsers(dest="do", required=True)
    a = sub.add_parser("add", help="an alarm, once or on some days")
    a.add_argument("time", metavar="HH:MM")
    a.add_argument("--days", default="", metavar="mon,tue,...")
    a.add_argument("--date", metavar="YYYY-MM-DD")
    a.add_argument("--name", default="")
    a = sub.add_parser("timer")
    a.add_argument("seconds", type=int)
    a.add_argument("--name", default="")
    a = sub.add_parser("remind", help="a reminder at one moment")
    a.add_argument("text")
    a.add_argument("--at", required=True, metavar='"YYYY-MM-DD HH:MM"')
    sub.add_parser("list").add_argument("--json", action="store_true")
    for name in ("remove", "on", "off"):
        sub.add_parser(name).add_argument("id", type=int)
    sub.add_parser("snooze").add_argument("minutes", type=int, nargs="?")
    sub.add_parser("stop", help="stop the ringing, or a snooze")
    sub.add_parser("missed", help="show what was missed (runs at login)")
    a = p.parse_args()
    if a.do == "list":
        show(ask("list"), a.json)
    elif a.do == "missed":
        missed()
    elif a.do == "add":
        show(ask("add", time=a.time, days=[d for d in a.days.lower().split(",") if d], date=a.date, name=a.name))
    elif a.do == "timer":
        show(ask("timer", seconds=a.seconds, name=a.name))
    elif a.do == "remind":
        show(ask("remind", text=a.text, at=a.at))
    elif a.do == "remove":
        ask("remove", id=a.id)
        print(f"{a.id} is removed")
    elif a.do in ("on", "off"):
        show(ask("switch", id=a.id, on=a.do == "on"))
    elif a.do == "snooze":
        show(ask("snooze", minutes=a.minutes))
    else:
        ask("stop")
        print("stopped")
