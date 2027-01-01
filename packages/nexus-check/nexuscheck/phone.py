# SPDX-License-Identifier: MIT
"""Does the phone still work as it should? Each look gives None (fine), a text (not fine) or Unknown."""
import glob
import json
import os
import re
import shutil
import subprocess

from .rules import GPU

PROTECTED = ("modemst1", "modemst2", "fsg", "fsc")


class Unknown(Exception):
    pass


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        raise Unknown


def out(*cmd, ok=(0,)):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10, env={**os.environ, "LC_ALL": "C.UTF-8"})  # with plain C, Qt puts a warning before the answer
    except (OSError, subprocess.TimeoutExpired):
        raise Unknown
    if ok and r.returncode not in ok:
        raise Unknown
    return r.stdout.strip()


def owners(f):
    """Only the owner's own session can answer this, not root."""
    def g():
        if os.geteuid() == 0:
            raise Unknown
        return f()
    return g


def modem_storage():
    ro = {}
    for u in glob.glob("/sys/class/block/sd*/uevent"):
        name = re.search(r"(?m)^PARTNAME=(.*)", read(u))
        if name and name[1] in PROTECTED:
            ro[name[1]] = read(os.path.dirname(u) + "/ro")
    if not ro:
        raise Unknown
    return None if sorted(ro) == sorted(PROTECTED) and set(ro.values()) == {"1"} else "the modem's own partitions are no longer read-only"


def modem_files():
    args = []
    for p in glob.glob("/proc/[0-9]*/comm"):
        try:
            if read(p) == "rmtfs":
                args = read(os.path.dirname(p) + "/cmdline").split("\0")
        except Unknown:
            pass
    if not args:
        raise Unknown
    flags = "".join(a[1:] for a in args if re.fullmatch(r"-\w+", a))
    return None if "r" in flags and "P" not in flags else "the modem service may write to the modem's partitions"


def graphics_limit():
    found = glob.glob("/sys/class/devfreq/*gpu*/max_freq")
    if not found:
        raise Unknown
    return None if all(int(read(f)) <= GPU for f in found) else "the graphics limit is above 1050 MHz"


def sleep():
    now = dict(re.findall(r"(?m)^(SuspendState|MemorySleepMode)=(\S*)", out("systemd-analyze", "cat-config", "systemd/sleep.conf")))
    return None if now == {"SuspendState": "freeze", "MemorySleepMode": "s2idle"} else "the kind of sleep was changed, and the phone may not wake up"


def masks():
    for n in ("rmtfs", "linux-modules-cleanup"):
        if os.path.realpath(f"/etc/systemd/system/{n}.service") != "/dev/null":
            return f"{n}.service is no longer switched off for good"


def environment():
    return "graphics settings of the shell reach every program" if re.search(r"(?m)^FD_MESA_DEBUG=.*gmem", out("systemctl", "--user", "show-environment")) else None


def drivers():
    return None if os.path.isdir(f"/usr/lib/modules/{os.uname().release}/kernel") else "the drivers of the running kernel are gone"


def space():
    return None if shutil.disk_usage("/").free > 1 << 30 else "less than 1 GB of storage is free"


def sources():
    return None if out("pacman-conf", "--repo-list").splitlines()[:1] == ["nexus"] else "our own package source no longer comes first"


def active(unit, text, *scope):
    def f():
        return None if out("systemctl", *scope, "is-active", unit, ok=None) in ("active", "activating") else text
    return f


def screen():
    bad = [x for x in out("hyprctl", "configerrors").splitlines() if x.strip() and x.strip() != "no errors"]
    return "the screen's settings have an error: " + bad[0][:200] if bad else None


def shell():
    try:
        json.loads(out("nexus-ipc", "status"))
    except (Unknown, ValueError):
        return "the home screen does not answer"


def sound():
    try:
        out("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
    except Unknown:
        return "there is no sound output"


# Must always be right, whoever changed it.
ALWAYS = {"modem storage": modem_storage, "modem service": modem_files, "graphics limit": graphics_limit, "sleep": sleep, "switched-off services": masks,
          "graphics settings": owners(environment), "drivers": drivers}
# Counts against a change only if it was fine before.
BEFORE = {"storage space": space, "package sources": sources, "ssh": active("sshd", "the connection to the computer is off"), "modem": active("ModemManager", "the modem service is off"),
          "calls": active("imsd", "the service for calls is off"), "sound service": owners(active("wireplumber", "the sound service is off", "--user")), "sound": owners(sound), "screen": owners(screen), "shell": owners(shell)}


def failed():
    bad = []
    for scope in ([], ["--user"]) if os.geteuid() else ([],):
        try:
            bad += [("user " if scope else "") + x.split()[0] for x in out("systemctl", *scope, "--failed", "--no-legend", "--plain").splitlines() if x.strip()]
        except Unknown:
            pass
    return sorted(bad)


def look():
    """{name: None, a text, or '?'}"""
    def ask(f):
        try:
            return f()
        except (Unknown, ValueError):
            return "?"
    return {"always": {k: ask(f) for k, f in ALWAYS.items()}, "before": {k: ask(f) for k, f in BEFORE.items()}, "failed": failed()}


def compare(was, now):
    """What a change broke. was may be None if nobody looked before."""
    res = []
    for k, v in now["always"].items():
        if v:
            res.append(("note", k, "could not be checked") if v == "?" else ("note", k, v + ", and was before") if was and was["always"].get(k) == v else ("FAIL", k, v))
    for k, v in now["before"].items():
        if v and v != "?" and (not was or was["before"].get(k) is None):
            res.append(("FAIL", k, v))
    known = was["failed"] if was else []
    return res + [("FAIL", u, "this service fails" + (" since the change" if was else "")) for u in now["failed"] if u not in known]
