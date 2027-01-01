# SPDX-License-Identifier: MIT
"""Does the screen still answer? Asked as root or as the owner; Hyprland and the Nexus screens, nothing else.

A dark screen answers, so a phone with its screen off is fine. Only what answered before a change can
be missed after it: without a session there is nothing to judge."""
import os
import pwd
import re
import signal
import socket
import subprocess
import time

SHELL = "/usr/share/nexus/shell"
RUN = "/run/user"
WHY = {"hyprland": "the screen (Hyprland) no longer answers", "shell": "the Nexus screens no longer answer"}
now, sleep = time.monotonic, time.sleep


def session():
    """(uid, gid, environment, Hyprland's folder) of whoever uses the screen, or None"""
    me = os.geteuid()
    try:
        uids = sorted(int(d) for d in os.listdir(RUN) if d.isdigit() and int(d) >= 1000) if me == 0 else [me]
    except OSError:
        return None
    for uid in uids:
        run = f"{RUN}/{uid}"
        try:
            found = [f"{run}/hypr/{d}" for d in os.listdir(run + "/hypr") if os.path.exists(f"{run}/hypr/{d}/.socket.sock")]
            p = pwd.getpwuid(uid)
        except (OSError, KeyError):
            continue
        if not found:
            continue
        folder = max(found, key=os.path.getmtime)
        try:
            with open(folder + "/hyprland.lock") as f:
                display = (f.read().splitlines() + ["", ""])[1]
        except OSError:
            display = ""
        return uid, p.pw_gid, {"PATH": "/usr/bin", "HOME": p.pw_dir, "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": run, "WAYLAND_DISPLAY": display,
                               "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/bus", "HYPRLAND_INSTANCE_SIGNATURE": os.path.basename(folder)}, folder
    return None


def owner(s, *cmd, wait=4):
    """What a command of the owner prints, or '' if it fails or is silent."""
    who = {"user": s[0], "group": s[1], "extra_groups": []} if os.geteuid() == 0 else {}
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=wait, cwd="/", env=s[2], **who).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def hyprland(folder, wait=3):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(wait)
        try:
            s.connect(folder + "/.socket.sock")
            s.sendall(b"/splash")
            return bool(s.recv(64))
        except OSError:  # silent or gone
            return False


def alive():
    """What answers now: {'hyprland', 'shell'} at best."""
    s = session()
    if not s or not hyprland(s[3]):
        return set()
    return {"hyprland", "shell"} if '"screen"' in owner(s, "quickshell", "ipc", "-p", SHELL, "call", "nexus", "status") else {"hyprland"}


def before():
    """What may be judged later. Asked twice, because one slow answer must not switch the protection off."""
    return alive() | alive()


def wait(had, limit=30, settle=3, every=2, need=3):
    """What is still missing after a change. It has to answer a few times in a row; slow is fine until the limit."""
    start, good = now(), 0
    sleep(settle)
    while True:
        missing = had - alive()
        good = 0 if missing else good + 1
        if good == need:
            return []
        if missing and now() - start >= limit:
            return sorted(missing)
        sleep(every)


def restart_shell(s):
    """nexus-shell starts its screens again when they end. If it gave up itself, Hyprland starts it."""
    for p in os.listdir("/proc"):
        try:
            if p.isdigit() and os.stat("/proc/" + p).st_uid == s[0]:
                with open(f"/proc/{p}/cmdline") as f:
                    args = f.read().split("\0")
                if os.path.basename(args[0]) == "quickshell" and SHELL in args and "ipc" not in args:
                    os.kill(int(p), signal.SIGKILL)
        except (OSError, UnicodeDecodeError):
            pass
    sleep(6)
    if "shell" not in alive():
        owner(s, "hyprctl", "dispatch", "hl.dsp.exec_cmd('nexus-shell')")


def mend(had):
    """After the old settings are back. Hyprland itself is never restarted: that closes every app."""
    s = session()
    if not s or not had:
        return
    owner(s, "hyprctl", "reload")
    if wait(had, 15, 2, 2, 1) == ["shell"]:  # not one that is only still starting
        restart_shell(s)


def tell(text, tries=10):
    """To the owner, as soon as the screens are back."""
    for n in range(tries):
        if n:
            sleep(2)
        if "shell" in alive() and (s := session()):
            sent = owner(s, "busctl", "--user", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify", "susssasa{sv}i",
                         "nexus-check", "0", "", "A change was put back", text, "0", "0", "0")
            owner(s, "quickshell", "ipc", "-p", SHELL, "call", "nexus", "toast", "CHANGE PUT BACK")
            if re.match(r"u \d", sent):
                return True
    return False
