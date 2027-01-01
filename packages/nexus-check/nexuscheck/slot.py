# SPDX-License-Identifier: MIT
"""One repair at a time: who changes the phone now, PERF_GUARD or FAULT_GUARD, and for which case.

Whoever wants to change something takes the turn first. It belongs to a running program (the agent's window, or the
command that repeats a repair), so a closed window or a crash gives it back without anybody having to clean up."""
import contextlib
import fcntl
import glob
import json
import os
import re
import shutil
import time

from . import repair

BUSY = 75  # somebody else is at work; the same number that the administrator's part uses


def path():
    return (os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.local/state/nexus")) + "/nexus-repair.json"


@contextlib.contextmanager
def _locked():
    os.makedirs(os.path.dirname(path()), mode=0o700, exist_ok=True)
    fd = os.open(path() + ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _write(s):
    fd = os.open(path() + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(s, f)
    os.replace(path() + ".new", path())


def born(pid):
    """When that program started, or None. Its number alone could belong to another one by now."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            f = f.read().rpartition(")")[2].split()
        return None if f[0] in "ZX" else int(f[19])
    except OSError:
        return None


def _now(file=None):
    """Who really has the turn: the program still runs, and the repair was not finished since. file: for a service, which has another folder."""
    try:
        with open(file or path()) as f:
            s = json.load(f)
        if born(s["pid"]) != s["born"]:
            return None
        m = repair.read(s["folder"]) or {}
        # Not "undone": a change that stopped the screen is put back while the same agent goes on, and a real undo releases it.
        return None if m.get("state") == "done" and m.get("end", 0) > s["t"] else s
    except (OSError, ValueError, KeyError, TypeError):
        return None


def holder():
    with _locked():
        return _now()


def at_work(file):
    """For a service, which has no such folder of its own: does somebody have the turn there?"""
    return _now(file) is not None


def take(who, case, folder):
    """None if the turn is ours now, otherwise whose it is."""
    with _locked():
        if s := _now():
            return s
        _write({"who": who, "case": case, "folder": folder, "t": time.time(), "pid": os.getpid(), "born": born(os.getpid())})


def hand_over(pid):
    """From here on the turn belongs to the agent's window."""
    with _locked():
        s = _now()
        if s and s["pid"] == os.getpid() and (b := born(pid)):
            _write({**s, "pid": pid, "born": b})


def release(who, case):
    with _locked():
        with contextlib.suppress(OSError, ValueError):
            with open(path()) as f:
                s = json.load(f)
            if (s.get("who"), s.get("case")) == (who, case):
                os.unlink(path())


def other(who, case):
    """Whose turn it is, unless it is nobody's or that case's own."""
    s = holder()
    return s if s and (s["who"], s["case"]) != (who, case) else None


def words(s):
    return f"{s['who']} is already working on case {s['case']}. Only one repair runs at a time: finish that one first, or close its window."


def wrap_up(mine):
    """Finish repairs that nobody is working on any more, so that our changes do not count as theirs. They can still be undone.
    Returns [(guard, case)]."""
    out = []
    for folder in sorted(glob.glob(glob.escape(os.path.expanduser("~/.local/state")) + "/*guard/repairs/case-*")):
        m = re.fullmatch(r".*/(\w+)guard/repairs/case-(\d+)", folder)
        if m and folder != mine and (repair.read(folder) or {}).get("state") == "open":
            repair.finish(folder)
            out.append((m[1].upper() + "_GUARD", int(m[2])))
    return out


def begin(folder, roots):
    """Copy the settings. If this case was worked on before, its first copies stay, so that one undo takes back everything."""
    new = folder + ".new"
    if os.path.exists(new) and not os.path.exists(folder):
        os.rename(new, folder)  # stopped halfway the last time
    shutil.rmtree(new, ignore_errors=True)
    old = repair.read(folder)
    if not old or old["state"] == "open":
        return repair.keep(folder, roots)
    # A file that somebody changed since is not ours any more, and after an undo nothing is.
    ours = [f for f in old.get("files", []) if old["state"] == "done" and repair.look(f["path"]) == f["now"]]
    m = repair.keep(new, roots + [f["path"] for f in ours])
    for f in ours:
        p = f["path"]
        with contextlib.suppress(FileNotFoundError):
            os.unlink(new + "/before" + p)
        if f["was"]:
            m["was"][p] = f["was"]
            if "sum" in f["was"]:
                os.makedirs(os.path.dirname(new + "/before" + p), mode=0o700, exist_ok=True)
                shutil.copyfile(folder + "/before" + p, new + "/before" + p)
        else:
            m["was"].pop(p, None)
    if old["state"] == "done" and old.get("commands"):
        m["commands"] = old["commands"]
    repair.write(new + "/repair.json", m)
    shutil.rmtree(folder)
    os.rename(new, folder)
    return m
