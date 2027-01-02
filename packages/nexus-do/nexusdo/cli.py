# SPDX-License-Identifier: MIT
"""nexus-do TEXT | --approve TOKEN | --actions. Answers with one line of JSON and ends with 0."""
import datetime as dt
import json
import os
import re
import secrets
import sys
import time
import traceback

from . import guide
from .actions import ACTIONS, Sorry, excuse, installed, question
from .understand import understand

LIFE = 120  # seconds an asked order can be approved


def folder():
    d = (os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") + "/nexus-do"
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def alive():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def keep(order):
    """Write the exact order down and return its token."""
    d = folder()
    for name in os.listdir(d):  # old ones
        try:
            if os.stat(f"{d}/{name}").st_mtime < time.time() - 2 * LIFE:
                os.unlink(f"{d}/{name}")
        except OSError:
            pass
    token = secrets.token_hex(16)
    with open(os.open(f"{d}/{token}", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({**order, "until": alive() + LIFE}, f)
    return token


def approve(token, now):
    gone = {"kind": "error", "say": "That question is no longer open. Please ask again."}
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        return gone
    path = f"{folder()}/{token}"
    mine = f"{path}.{os.getpid()}"
    try:
        os.rename(path, mine)  # only one can have it
        with open(mine, encoding="utf-8") as f:
            order = json.load(f)
        os.unlink(mine)
    except (OSError, ValueError):
        return gone
    if not order["until"] - LIFE <= alive() <= order["until"]:
        return gone
    return perform(order["lang"], order["action"], order["args"], now)


def perform(lang, action, args, now):
    try:
        return {"kind": "done", "say": ACTIONS[action](lang, now, **args)}
    except Sorry as e:
        return {"kind": "error", "say": excuse(e, lang)}


def answer(text, now):
    found = understand(text, now.date(), installed)
    if not found:
        return {"kind": "agent", "say": "", "text": text}
    lang, action, args = found
    try:
        ask = question(action, lang, now, args)
    except Sorry as e:
        return {"kind": "error", "say": excuse(e, lang)}
    if ask:
        return {"kind": "ask", "say": ask[0], "token": keep({"lang": lang, "action": action, "args": ask[1]})}
    return perform(lang, action, args, now)


def main():
    args = sys.argv[1:]
    if args in (["--actions"], ["--help"], ["-h"]):
        return print(guide.text())
    try:
        if args[:1] == ["--approve"]:
            r = approve(args[1], dt.datetime.now()) if len(args) == 2 else {"kind": "error", "say": "Usage: nexus-do --approve TOKEN"}
        else:
            text = " ".join(args[1:] if args[:1] == ["--"] else args).strip()
            r = answer(text, dt.datetime.now()) if text else {"kind": "error", "say": "Say what you want."}
    except Exception:  # noqa: BLE001  the screens always get an answer
        traceback.print_exc()
        r = {"kind": "error", "say": "Something went wrong."}
    print(json.dumps(r, ensure_ascii=False))
