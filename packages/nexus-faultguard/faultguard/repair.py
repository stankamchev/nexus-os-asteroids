# SPDX-License-Identifier: MIT
"""Backup and undo of a repair.

Before a repair the settings are copied; afterwards only what really changed is kept,
with its state before and after. Undo puts back a file only if nobody changed it since.
The owner's part runs as the owner. The administrator's part is this file run as root,
through the window in which the owner allows the command with their password."""
import contextlib
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

OWN = [".config/" + x for x in ("hypr", "nexus", "quickshell", "uwsm", "systemd", "environment.d", "foot", "pipewire", "wireplumber", "autostart", "xdg-desktop-portal",
                                "fontconfig", "gtk-3.0", "gtk-4.0", "mimeapps.list", "hyprland-mimeapps.list", "xdg-terminals.list", "chromium-flags.conf", "brave-flags.conf", "perfguard")] \
    + [".local/share/applications", ".local/share/systemd", ".bashrc", ".bash_profile", ".profile"]
SYSTEM = ["/etc", "/usr/local"]
SKIP = re.compile(r"^/etc/(resolv\.conf|adjtime|mtab|ld\.so\.cache|\.updated|pacman\.d/gnupg(/.*)?)$|^/etc/.*\.pwd\.lock$")
ROOT = "/var/lib/faultguard/undo"
BIG = 4 << 20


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


def restore(folder, f, when="/before"):
    """Put one file back. Returns '' or why not."""
    p, was = f["path"], f["was"]
    if look(p) == was:
        return ""
    if look(p) != f["now"]:
        return "changed again since the repair, left as it is"
    if was is None:
        os.unlink(p)
        return ""
    if "big" in was:
        return "too large, it was not copied"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    new = p + ".faultguard"
    with contextlib.suppress(FileNotFoundError):
        os.unlink(new)
    if "link" in was:
        os.symlink(was["link"], new)
    else:
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as to, open(folder + when + p, "rb") as old:
            shutil.copyfileobj(old, to)
    if os.geteuid() == 0:
        os.chown(new, was["uid"], was["gid"], follow_symlinks=False)
    if "link" not in was:
        os.chmod(new, was["mode"])
    os.replace(new, p)
    return ""


def same(a, b):
    """The same content, whoever wrote it."""
    return (a is None and b is None) or bool(a and b and any(k in a and a.get(k) == b.get(k) for k in ("sum", "link")))


def fits(f):
    """The repair of this file is gone, and nothing else took its place."""
    here = look(f["path"])
    return not same(here, f["now"]) and same(here, f["was"])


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


def own(home, case):
    return f"{home}/.local/state/faultguard/repairs/case-{case:03d}"


def steps(case, root=None):
    """Folders of the administrator's part, oldest first: one for each allowed command."""
    root = root or ROOT
    with contextlib.suppress(OSError):
        return [f"{root}/{n}" for n in sorted(os.listdir(root)) if n.startswith(f"case-{case:03d}-")]
    return []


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
    if add and call(["pacman", "-U", "--noconfirm", *add]):
        bad.append(["packages", "pacman refused the old versions"])
    if drop and call(["pacman", "-R", "--noconfirm", *drop]):
        bad.append(["packages", "pacman refused to remove " + ", ".join(drop)])
    return bad


def as_root(argv):
    """repair.py run CASE COMMAND [PATH...] | repair.py undo CASE"""
    what, case = argv[0], int(argv[1])
    os.umask(0o077)
    os.makedirs(ROOT, mode=0o700, exist_ok=True)
    if what == "run":
        for p in argv[3:]:
            if not trusted(p):
                print(f"{p} can't be backed up safely as administrator. Nothing was run.")
                return 126
        folder = f"{ROOT}/case-{case:03d}-{time.time_ns()}"
        keep(folder, SYSTEM + [os.path.normpath(p) for p in argv[3:]], packages())
        sys.stdout.flush()
        code = 1
        try:
            code = subprocess.call(["bash", "-c", argv[2]], umask=0o022, cwd="/")
        finally:
            m = finish(folder, packages())
            if not m["files"] and not m["packages"]:
                shutil.rmtree(folder)
        return code
    failed = 0
    for folder in reversed(steps(case)):
        m = read(folder)
        if m and m["state"] == "done":
            bad = put_back_packages(m["packages"])
            for path, why in undo(folder):
                print(path + ": " + (why or "put back"))
                failed += bool(why)
            for name, why in bad:
                print(f"{name}: {why}")
            failed += len(bad)
    subprocess.call(["systemctl", "daemon-reload"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(as_root(sys.argv[1:]))
