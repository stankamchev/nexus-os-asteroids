# SPDX-License-Identifier: MIT
"""Was something repaired just before this began? Then the owner is asked whether to undo it.

A dead screen is put back at once (trial.py). Slower, hotter or a new crash proves nothing: that may be
chance, so here nothing is undone, only connected. Looked up when there is something to tell, so it costs nothing in between."""
import contextlib
import glob
import os
import re
import time

from . import repair

WATCH = 300  # what begins this soon after a repair may come from it
GUARDS = {"perf": "PERF_GUARD", "fault": "FAULT_GUARD"}


def touched(paths):
    """When these were changed. A deleted file is seen in its folder."""
    out = []
    for p in paths:
        with contextlib.suppress(OSError):
            out.append(os.lstat(p if os.path.lexists(p) else os.path.dirname(p)).st_ctime)
    return out


def _part(folder):
    """(from, until) in which this repair changed something, or None."""
    m = repair.read(folder)
    if not m:
        return None
    if m["state"] == "done" and (m.get("files") or m.get("packages")):
        return m["t"], m["end"]
    if m["state"] == "open":
        t = touched(p for p, _ in repair.changed(folder))
        return (min(t), max(t)) if t else None
    return None


def repairs(home, root=None, acting=contextlib.nullcontext):
    """{(guard, case): (from, until)} of everything that was changed and not undone. acting: reads the owner's part with the owner's rights."""
    out = {}

    def add(who, case, part):
        if part:
            a, b = out.get((who, case), part)
            out[who, case] = min(a, part[0]), max(b, part[1])

    for k, who in GUARDS.items():
        with acting():
            for f in glob.glob(f"{glob.escape(home)}/.local/state/{k}guard/repairs/case-*"):
                if m := re.fullmatch(r"case-(\d+)", os.path.basename(f)):
                    add(who, int(m[1]), _part(f))
    for f in glob.glob(glob.escape(root or repair.ROOT) + "/*"):
        if m := re.fullmatch(r"(case|perf)-(\d+)-\d+", os.path.basename(f)):
            add(GUARDS["perf" if m[1] == "perf" else "fault"], int(m[2]), _part(f))
    return out


def before(t, home, root=None, acting=contextlib.nullcontext, window=WATCH):
    """The repair that something which began at t may come from: {who, case, ago}, or None."""
    found = [(until, who, case, start) for (who, case), (start, until) in repairs(home, root, acting).items() if start - 1 <= t <= until + window]
    if not found:
        return None
    until, who, case, _ = max(found)
    return {"who": who, "case": case, "ago": max(0, round(t - until))}


def words(r):
    """For the notification."""
    n = r["ago"] / 60
    when = "just after" if n < 1.5 else f"{round(n)} minutes after" if n < 90 else "after"
    return f"It began {when} the repair of {r['who']} case {r['case']}. Undo that repair?"


def undo(r):
    """The command that does it."""
    return f"{'perfguard' if r['who'] == 'PERF_GUARD' else 'faultguard'} undo {int(r['case'])}"


def undone(r, home, root=None, acting=contextlib.nullcontext):
    return (r["who"], r["case"]) not in repairs(home, root, acting)
