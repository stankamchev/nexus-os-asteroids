# SPDX-License-Identifier: MIT
"""Decides what in the log is a real fault. Most of what the kernel calls an error is not."""
import hashlib
import json
import os
import re
import time

from perfguard.procs import CRITICAL

from .journal import CORE, FAILED, JOB, SCREEN, STUCK

KERNEL, SYSTEMD, COREDUMPS, HYPR, PACKAGES = LAYERS = ("KERNEL", "SYSTEMD", "COREDUMPS", "HYPR", "PACKAGES")
SIGNALS = {"SIGSEGV": "used memory that was not its own", "SIGABRT": "stopped itself after an error it could not handle", "SIGBUS": "could not read its memory",
           "SIGILL": "hit an instruction this processor does not know", "SIGFPE": "did an impossible calculation", "SIGTRAP": "stopped itself after an internal check failed",
           "SIGSYS": "asked the kernel for something it may not do"}
RESULTS = {"exit-code": "ended with an error", "signal": "was killed", "timeout": "did not answer in time", "watchdog": "hung and was stopped",
           "start-limit-hit": "failed too often and was given up", "oom-kill": "was closed because memory ran out", "resources": "could not get what it needs to start",
           "protocol": "did not report that it was ready", "dependency": "could not start because something it needs failed", "condition": "was not allowed to start"}
# What a fault in the kernel really looks like: pattern, short code, severity, what it means. Group 1 names the part.
KERNEL_FAULTS = [(re.compile(rx), code, sev, text) for rx, code, sev, text in (
    (r"(Kernel panic)", "panic", "CRIT", "The kernel stopped"),
    (r"(Oops|Internal error|Unable to handle kernel)", "oops", "CRIT", "The kernel made a serious mistake"),
    (r"^()BUG: ", "bug", "CRIT", "The kernel made a serious mistake"),
    (r"(soft lockup|hard LOCKUP|detected stalls?|self-detected stall)", "lockup", "CRIT", "A processor core hung"),
    (r"task (\S+?):\d+ blocked for more than", "hung", "ERR", "A program hangs inside the kernel"),
    (r"^WARNING: (?:CPU.* at )?(?:\S+/)?(\S+\.[chS]:\d+)", "warning", "ERR", "The kernel noticed something that should never happen"),
    (r"remoteproc (?:\S+ )?(\S+?):? (?:crash detected|fatal error|watchdog received|handling crash)", "coprocessor", "CRIT", "A helper processor crashed"),
    (r"\b(ath1[012]k\w*)\b.*(?:firmware crashed|fatal|recovery|failed to (?:start|recover|reset))", "wifi", "ERR", "The Wi-Fi driver had to recover"),
    (r"\b(adreno|msm(?:_dpu|_gpu|_drm)?)\b.*(?:gpu fault|hangcheck|offending task|recover)", "graphics", "ERR", "The graphics chip hung and was reset"),
    (r"\b(EXT4-fs|BTRFS|F2FS-fs|FAT-fs)\b.*(?:error|corrupt)", "filesystem", "CRIT", "Files on the storage may be damaged"),
    (r"\b(ufshcd\S*|sd[a-z]\d*)\b.*(?:I/O error|abort|link is broken|reset failed)", "storage", "CRIT", "The storage did not answer"),
    (r"(\w+): module verification failed", "module", "ERR", "A kernel module does not belong to this kernel"),
    (r"(\w+): (?:disagrees about version of symbol|Unknown symbol)", "module", "ERR", "A kernel module does not fit this kernel"),
)]
SKIP_FRAMES = re.compile(r"^(abort|raise|gsignal|n/a|__pthread_kill\w*|pthread_kill\w*|__libc_\w+|__assert\w*|g_assert\w*|g_log\w*|_g_log\w*|g_logv|__restore_rt|__kernel_rt_sigreturn)$")
SKIP_LIBS = re.compile(r"^(libc\.so|libc-|ld-linux|linux-vdso|n/a)")
ANDROID = ("/system/", "/vendor/", "/apex/", "/product/", "/system_ext/", "/data/app/")
COLOUR = re.compile(r"\x1b\[[0-9;]*m")


def crashed(message):
    """The trace of the thread that crashed. It comes first; the others only waited."""
    rows = [x.strip() for x in message.splitlines() if x.lstrip().startswith(("#", "Stack trace"))]
    end = next((i for i, x in enumerate(rows) if i and x.startswith("Stack trace")), len(rows))
    return rows[:end][:30]


def top(rows):
    """The first place in the trace that says something: not the crash handling itself."""
    for m in filter(None, (re.match(r"#\d+\s+0x[0-9a-f]+ (\S+) \((\S+)(?: \+ (0x[0-9a-f]+))?", x) for x in rows)):
        lib = m[2] if m[2] == "n/a" else os.path.basename(m[2])
        if not SKIP_FRAMES.match(m[1]) and not SKIP_LIBS.match(lib):
            return f"{m[1]} in {lib}"
        if m[1] == "n/a" and m[3] and not SKIP_LIBS.match(lib):
            return f"{lib} at {m[3]}"
    return ""


def steady(name):
    """run-u1234.service and app-Brave-99.scope are the same program every time."""
    return re.sub(r"(?<=[-_u@])\d{2,}(?=\.|-|$)", "N", re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m[1], 16)), name))


def fault(layer, name, code, title, severity="ERR", frame="", **more):
    fp = hashlib.sha256("|".join((layer, name, code, frame)).encode()).hexdigest()[:12]
    return {"fp": fp, "layer": layer, "name": name, "code": code, "title": title, "severity": severity, "frame": frame, "android": False, "unit": "",
            "user": False, "exe": "", "pid": 0, "text": [], "t": time.time(), **more}


def coredump(e):
    exe, comm, group = e.get("COREDUMP_EXE", ""), e.get("COREDUMP_COMM", ""), e.get("COREDUMP_CGROUP", "")
    name, sig = os.path.basename(exe) or comm or "a program", e.get("COREDUMP_SIGNAL_NAME") or "crash"
    android = "lxc.payload" in group or exe.startswith(ANDROID)
    user, unit = e.get("COREDUMP_USER_UNIT", ""), e.get("COREDUMP_UNIT", "")
    raw = user or unit
    unit = "waydroid" if android else steady(raw)
    trace = crashed(e.get("MESSAGE", ""))
    tried = unit.startswith("session-")  # started by hand in a terminal
    core = not android and not tried and (name in CRITICAL or comm in CRITICAL)
    return fault(COREDUMPS, name, sig, f"{name} crashed", "CRIT" if core else "ERR", top(trace), android=android, unit=unit, journal=raw, user=bool(user), exe=exe,
                 pid=int(e.get("COREDUMP_PID") or 0), text=trace,
                 why=f"{'The Android program' if android else 'The program'} {SIGNALS.get(sig, 'ended with ' + sig)}.")


def unit(e, owner):
    user = e.get("USER_UNIT", "")
    # Every account has its own set of desktop services. Only the owner's matter: an administrator who logs in has no sound, and needs none.
    if user and e.get("_UID") != str(owner):
        return None
    result = e.get("UNIT_RESULT") or e.get("JOB_RESULT") or ""
    if result in ("core-dump", "success", "done", "canceled", "skipped", "") or (e["MESSAGE_ID"] == JOB and result == "failed"):
        return None  # the crash, or the failure itself, is reported on its own
    full = user or e.get("UNIT", "")
    # While the phone falls asleep, logins are frozen and a new one is refused. And a login of another account is not the owner's business.
    login = re.match(r"(?:user-runtime-dir@|user@|user-)(\d+)\.(?:service|slice)$", full)
    if result == "frozen" or login and login[1] != str(owner) or full.endswith(".scope") and result == "dependency":
        return None
    name = steady(full)
    short = name.removesuffix(".service")
    crit = result == "start-limit-hit" or short in CRITICAL
    return fault(SYSTEMD, name, "failed", f"{short} {RESULTS.get(result, 'failed')}", "CRIT" if crit else "ERR", unit=full, user=bool(user), result=result,
                 text=[e.get("MESSAGE", "")], why=f"The service {RESULTS.get(result, 'failed: ' + result)}.")


def kernel(e):
    if e.get("SYSLOG_FACILITY", "0") != "0":
        return None  # Android's programs write here too
    msg = e.get("MESSAGE", "")
    for rx, code, sev, text in KERNEL_FAULTS:
        m = rx.search(msg)
        if m and code == "warning" and msg.endswith("swapper/0/1"):
            return None  # a driver complains while the phone starts, every time
        if m:
            part = m[1] if m[1] and code not in ("oops", "panic", "lockup") else "kernel"
            return fault(KERNEL, steady(part), code, text, sev, text=[msg], why=text + ".")
    return None


def screen(e):
    """Errors of the programs that draw the screen, from what they print."""
    msg = COLOUR.sub("", e.get("MESSAGE", ""))
    load = ("quickshell", "load", "A screen could not be loaded", "CRIT")
    why = "One of the phone's screens did not start."
    if "ERROR" in msg and "caused by @" in msg:  # the lines after it say where; they belong to the same case
        return fault(HYPR, *load, text=[msg.strip()], why=why, more=True)
    m = re.search(r"(?:@|/)?([\w./-]+\.qml)[:\[](\d+)[^ ]*:?.*?((?:Type|Reference|Syntax)Error.*|is not a type.*|unavailable.*|Cannot (?:assign|override).*)", msg)
    if m:
        where = os.path.basename(m[1])
        return fault(HYPR, where, "qml", f"A screen has an error: {where}", "ERR", m[3][:80], text=[msg], why="Part of a screen does not work as it should.")
    if "ERROR" in msg and "Failed to load configuration" in msg:
        return fault(HYPR, *load, text=[msg.strip()], why=why)
    return None


def stuck(e):
    """What the check after a press of the power button found."""
    if not e.get("MESSAGE", "").startswith("STUCK "):
        return None
    x = json.loads(e["MESSAGE"][6:])
    whole = x["name"] == "Hyprland"
    why = "The program that draws the screen did not answer when you pressed the power button. " if whole else "The home and lock screens did not answer when you pressed the power button, so they were started again. "
    return fault(HYPR, x["name"], "stuck", "The screen was stuck", "CRIT", x["frame"], text=x["text"], why=why + "Where it hung was saved.")


def classify(e, owner=1000):
    kind, f = e.get("MESSAGE_ID"), None
    if kind == CORE:
        f = coredump(e)
    elif kind in (FAILED, JOB):
        f = unit(e, owner)
    elif e.get("_TRANSPORT") == "kernel":
        f = kernel(e)
    elif e.get("_SYSTEMD_UNIT") == STUCK:
        f = stuck(e)
    elif e.get("_SYSTEMD_USER_UNIT") == SCREEN:
        f = screen(e)
    if f:
        at = e.get("COREDUMP_TIMESTAMP") or e.get("__REALTIME_TIMESTAMP")
        f["t"] = int(at) / 1e6 if at else f["t"]
        f["cursor"] = e.get("__CURSOR", "")
    return f
