# SPDX-License-Identifier: MIT
"""Backup and undo of a repair.

Before a repair the settings are copied; afterwards only what really changed is kept,
with its state before and after. What breaks a fixed rule is put back at once. Undo puts back a file only if nobody changed it since.
The owner's part runs as the owner. trial.py runs the administrator's part as root,
through the window in which the owner allows the command with their password."""
import contextlib
import difflib
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time

from . import files as rules_for, phone

OWN = [".config/" + x for x in ("hypr", "nexus", "quickshell", "uwsm", "systemd", "environment.d", "foot", "pipewire", "wireplumber", "autostart", "xdg-desktop-portal",
                                "fontconfig", "gtk-3.0", "gtk-4.0", "mimeapps.list", "hyprland-mimeapps.list", "xdg-terminals.list", "chromium-flags.conf", "brave-flags.conf", "perfguard")] \
    + [".local/share/applications", ".local/share/systemd", ".bashrc", ".bash_profile", ".profile"]
SYSTEM = [
    "/etc", "/usr/local",
    "/usr/lib/nexus-check", "/usr/lib/nexus-perfguard", "/usr/lib/nexus-faultguard",
    "/usr/bin/nexus-check", "/usr/bin/perfguard", "/usr/bin/faultguard",
    "/usr/lib/systemd/system/nexus-asteroids-rmtfs.service",
    "/usr/lib/systemd/system/nexus-asteroids-rmtfs.service.d",
    "/usr/lib/systemd/system/rmtfs.service",
    "/usr/lib/systemd/system/perfguardd.service",
    "/usr/lib/systemd/system/faultguardd.service",
    "/usr/lib/systemd/system/faultguard-stuck.service",
    "/usr/lib/systemd/system/nexus-check-recover.service",
    "/usr/lib/udev/rules.d/10-nexus-storage.rules",
    "/usr/lib/udev/rules.d/80-asteroids-gpu.rules",
    "/usr/lib/udev/rules.d/80-asteroids-ufs-pm.rules",
    "/usr/lib/systemd/sleep.conf.d/10-nexus.conf",
]
SKIP = re.compile(r"^/etc/(resolv\.conf|adjtime|mtab|ld\.so\.cache|\.updated|pacman\.d/gnupg(/.*)?)$|^/etc/.*\.pwd\.lock$")
ROOT = "/var/lib/faultguard/undo"
BIG = 4 << 20
BAD = 65  # the check refused the change


def look(path):
    """What is there now: None, or enough to recognise and restore it."""
    try:
        s = os.lstat(path)
    except OSError:
        return None
    out = {"mode": stat.S_IMODE(s.st_mode), "uid": s.st_uid, "gid": s.st_gid}
    if stat.S_ISLNK(s.st_mode):
        return {**out, "link": os.readlink(path)}
    if not stat.S_ISREG(s.st_mode):
        return None  # folders come back with their files
    if s.st_size > BIG:
        return {**out, "big": [s.st_size, s.st_mtime_ns]}
    try:
        with open(path, "rb") as f:
            return {**out, "sum": hashlib.sha256(f.read()).hexdigest()}
    except OSError:
        return None


def files(roots):
    for r in roots:
        if os.path.isdir(r) and not os.path.islink(r):
            for d, dirs, names in os.walk(r):
                dirs[:] = [x for x in dirs if not SKIP.match(f"{d}/{x}")]
                for n in names + [x for x in dirs if os.path.islink(f"{d}/{x}")]:
                    if not SKIP.match(f"{d}/{n}"):
                        yield f"{d}/{n}"
        elif os.path.lexists(r):
            yield r


def packages():
    try:
        out = subprocess.run(["pacman", "-Q"], capture_output=True, text=True, env={"PATH": "/usr/bin", "LC_ALL": "C"}).stdout
    except OSError:
        return {}
    return dict(x.split(" ", 1) for x in out.splitlines() if " " in x)


def write(path, obj):
    with open(path + ".new", "w") as f:
        json.dump(obj, f)
    os.replace(path + ".new", path)


def read(folder):
    try:
        with open(folder + "/repair.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def copy(path, folder, when="/before"):
    to = folder + when + path
    os.makedirs(os.path.dirname(to), mode=0o700, exist_ok=True)
    shutil.copyfile(path, to, follow_symlinks=False)


def keep(folder, roots, pk=None):
    """Copy everything below roots. Can be called again to add more."""
    m = read(folder) or {"t": time.time(), "state": "open", "roots": [], "was": {}, "packages": pk}
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for p in files(r for r in roots if r not in m["roots"]):
        if p not in m["was"] and (now := look(p)):
            m["was"][p] = now
            if "sum" in now:
                copy(p, folder)
    m["roots"] += [r for r in roots if r not in m["roots"]]
    write(folder + "/repair.json", m)
    return m


def diff(path, folder, was, now):
    """Lines that changed, for people. Nothing from files that not everybody on this phone may read."""
    for x in (was, now):
        if x and ("sum" not in x or not x["mode"] & 0o004):
            return []
    def lines(p):
        with open(p, encoding="utf-8") as f:
            return f.read().splitlines()
    try:
        d = list(difflib.unified_diff(lines(folder + "/before" + path) if was else [], lines(path) if now else [], lineterm="", n=1))[2:]
    except (OSError, UnicodeDecodeError):
        return []
    return d[:40] + ([f"... {len(d) - 40} more lines"] if len(d) > 40 else [])


def finish(folder, pk=None):
    """The repair is over: note what changed and drop all other copies."""
    m = read(folder)
    if not m or m["state"] != "open":
        return m
    here = {p: look(p) for p in files(m["roots"])}
    m["files"] = []
    for p in sorted({*m["was"], *here}):
        was, now = m["was"].get(p), here.get(p)
        if was != now:
            if now and "sum" in now:  # so that it can be done again
                copy(p, folder, "/after")
            m["files"].append({"path": p, "was": was, "now": now, "diff": diff(p, folder, was, now)})
    kept = {"/before" + f["path"] for f in m["files"]}
    for p in m["was"]:
        if "/before" + p not in kept:
            with contextlib.suppress(OSError):
                os.unlink(folder + "/before" + p)
    for d, _, _ in os.walk(folder + "/before", topdown=False):
        with contextlib.suppress(OSError):
            os.rmdir(d)
    if m["packages"] is not None and pk is not None:
        m["packages"] = [[n, m["packages"].get(n), pk.get(n)] for n in sorted({*m["packages"], *pk}) if m["packages"].get(n) != pk.get(n)]
    else:
        m["packages"] = []
    m["was"], m["state"], m["end"] = {}, "done", time.time()
    write(folder + "/repair.json", m)
    return m


def changed(folder):
    """[(path, copy from before or None)] of a repair that is still open."""
    m = read(folder)
    if not m or m["state"] != "open":
        return []
    here = {p: look(p) for p in files(m["roots"])}
    return [(p, folder + "/before" + p if "sum" in (m["was"].get(p) or {}) else None) for p in sorted({*m["was"], *here}) if m["was"].get(p) != here.get(p)]


def restore(folder, f, when="/before"):
    """Put one file back. Returns '' or why not."""
    p, was = f["path"], f["was"]
    here = look(p)
    if here == was:
        return ""
    if here != f["now"]:
        return "changed again since the repair, left as it is"
    if os.geteuid() == 0 and not trusted(p):
        return "path is no longer in a trusted root-owned directory"
    if was is None:
        os.unlink(p)
        return ""
    if "big" in was:
        return "too large, it was not copied"
    parent = os.path.dirname(p)
    os.makedirs(parent, exist_ok=True)
    if "link" in was:
        new = os.path.join(parent, f".nexus-restore-{secrets.token_hex(6)}")
        try:
            os.symlink(was["link"], new)
            if os.geteuid() == 0:
                os.chown(new, was["uid"], was["gid"], follow_symlinks=False)
            os.replace(new, p)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(new)
            raise
    else:
        fd, new = tempfile.mkstemp(dir=parent, prefix=".nexus-restore-")
        try:
            with os.fdopen(fd, "wb") as to, open(folder + when + p, "rb") as old:
                shutil.copyfileobj(old, to)
                if os.geteuid() == 0:
                    os.fchown(to.fileno(), was["uid"], was["gid"])
                os.fchmod(to.fileno(), was["mode"])
            os.replace(new, p)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(new)
            raise
    return ""


def same(a, b):
    """The same content, whoever wrote it."""
    return (a is None and b is None) or bool(a and b and any(k in a and a.get(k) == b.get(k) for k in ("sum", "link")))


def fits(f):
    """The repair of this file is gone, and nothing else took its place."""
    here = look(f["path"])
    return not same(here, f["now"]) and same(here, f["was"])


def check(folder):
    """The owner's part, still open: what is wrong with it. Without an earlier look only the lasting rules count."""
    m = read(folder) or {}
    gone = []
    if m.get("state") == "open" and "why" in m:  # said once, then the agent may go on
        gone = [("FAIL", "the screen", m.pop("why"))]
        write(folder + "/repair.json", m)
    now = phone.look()
    try:
        with open(folder + "/phone.json") as f:
            was = json.load(f)
        found = phone.compare(was, now)
    except (OSError, ValueError, KeyError):
        found = phone.compare(None, {**now, "before": {}, "failed": []})
    return gone + rules_for.judge(changed(folder)) + found


def remember(folder):
    """How the phone is before the repair, looked up in the background, and somebody who watches the screen meanwhile."""
    exe, quiet = shutil.which("nexus-check"), {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not exe:
        return
    with contextlib.suppress(OSError):
        subprocess.Popen([exe, "phone", "--save", folder + "/phone.json"], start_new_session=True, **quiet)
    unit = "nexus-check-" + "-".join(os.path.normpath(folder).split("/")[-3::2])
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        if subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--unit=" + unit, exe, "guard", folder], timeout=5, **quiet).returncode == 0:
            return
    with contextlib.suppress(OSError):  # a second one ends by itself
        subprocess.Popen([exe, "guard", folder], start_new_session=True, **quiet)


def again(folder):
    """Repeat the changes of an earlier repair. Returns the paths that were changed."""
    out = []
    for f in (read(folder) or {}).get("files", []):
        if fits(f):
            turned = {**f, "was": f["now"], "now": look(f["path"])}
            if not restore(folder, turned, "/after"):
                out.append(f["path"])
    return out


def ran(folder, command):
    """Note a command that the owner allowed."""
    m = read(folder)
    if m:
        m.setdefault("commands", []).append(command)
        write(folder + "/repair.json", m)


def undo(folder):
    """Returns [(path, '' or why not)]."""
    m = finish(folder) if (read(folder) or {}).get("state") == "open" else read(folder)
    if not m or m["state"] != "done":
        return []
    out = []
    for f in m["files"]:
        try:
            out.append((f["path"], restore(folder, f)))
        except OSError as e:
            out.append((f["path"], e.strerror or str(e)))
    m["state"], m["failed"] = "undone", [[p, why] for p, why in out if why]
    write(folder + "/repair.json", m)
    return out


def own(home, case, guard="faultguard"):
    return f"{home}/.local/state/{guard}/repairs/case-{case:03d}"


def tag(case):
    """Both guards count from 1: 12 is a case of FAULT_GUARD, p12 one of PERF_GUARD."""
    m = re.fullmatch(r"(p?)(\d+)", str(case))
    if not m:
        raise ValueError("no such case")
    return f"{'perf' if m[1] else 'case'}-{int(m[2]):03d}"


def steps(case, root=None):
    """Folders of the administrator's part, oldest first: one for each allowed command."""
    root = root or ROOT
    with contextlib.suppress(OSError):
        return [f"{root}/{n}" for n in sorted(os.listdir(root)) if n.startswith(tag(case) + "-")]
    return []


def summary(own, admin, home, running=False):
    """Both parts as one, for the owner to read: what was changed, and whether it can be undone. None if nothing was."""
    parts = [m for m in [own, *admin] if m]
    files = [(f, m) for m in parts for f in m.get("files", [])]
    changed = [x for m in parts for x in (m["packages"] or []) if isinstance(x, list)]
    if not (running or files or changed):
        return None
    states = {m["state"] for m in parts if m.get("files") or m["state"] == "open" or any(isinstance(x, list) for x in m["packages"] or [])}
    return {"state": "running" if running or "open" in states else "done" if "done" in states else "undone", "packages": changed,
            "files": [{"path": f["path"].replace(home + "/", "~/"), "what": "new" if not f["was"] else "removed" if not f["now"] else "changed", "diff": f["diff"],
                       "admin": m is not own, "undone": m["state"] == "undone"} for f, m in files][:60],
            "admin": any(m["state"] == "done" for m in admin),
            "failed": [x for m in parts for x in m.get("failed", [])]}


def trusted(path):
    """Root puts files back only where nobody else could have swapped a folder."""
    path = os.path.normpath(path)
    if not path.startswith("/") or path == "/" or re.match(r"/(proc|sys|dev|run|boot|efi|firmware)(/|$)", path):
        return False
    d = path if os.path.isdir(path) else os.path.dirname(path)
    while True:
        try:
            s = os.lstat(d)
        except OSError:
            return False
        if stat.S_ISLNK(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            return False
        if d == "/":
            return True
        d = os.path.dirname(d)


def old_package(name, version, places=("/var/cache/pacman/pkg", "/var/lib/nexus/repo")):
    for d in places:
        with contextlib.suppress(OSError):
            for n in os.listdir(d):
                if n.startswith(f"{name}-{version}-") and re.fullmatch(r"[^-]+\.pkg\.tar\.\w+", n[len(f"{name}-{version}-"):]):
                    return f"{d}/{n}"
    return None


def put_back_packages(changed, call=subprocess.call, here=packages):
    """The versions from before. Returns what did not work."""
    add, drop, bad, here = [], [], [], here() if changed else {}
    for name, was, now in changed:
        if here.get(name) == was:
            continue
        if here.get(name) != now:
            bad.append([name, "changed again since the repair, left as it is"])
        elif was is None:
            drop.append(name)
        elif f := old_package(name, was):
            add.append(f)
        else:
            bad.append([name, f"version {was} is no longer on the phone"])
    if drop and call(["pacman", "-R", "--noconfirm", *drop]):
        bad.append(["packages", "pacman refused to remove " + ", ".join(drop)])
    if add and call(["pacman", "-U", "--noconfirm", *add]):
        bad.append(["packages", "pacman refused the old versions"])
    return bad
