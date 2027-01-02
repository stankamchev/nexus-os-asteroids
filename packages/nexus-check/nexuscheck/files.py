# SPDX-License-Identifier: MIT
"""Is a file whole and understood by the program that reads it?

judge() looks at changed files, package() at a package before it is installed. Every
answer is (FAIL | note, path, text). A missing tool is a note, never a pass."""
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import tomllib
import xml.etree.ElementTree

from . import rules

QMLLINT = "/usr/lib/qt6/bin/qmllint"
BIG = 4 << 20


# Without these nobody gets in, or the phone does not start.
LIFE = r"/etc/(passwd|shadow|group|fstab|sudoers|pacman\.conf|ssh/sshd_config|pam\.d/[^/]+|sddm\.conf\.d/[^/]+)"


class Missing(Exception):
    pass


def tool(*cmd, timeout=40, **kw):
    exe = shutil.which(cmd[0], path="/usr/bin:/usr/lib/qt6/bin")
    if not exe:
        raise Missing(cmd[0])
    r = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, errors="replace", timeout=timeout, env={"PATH": "/usr/bin", "LC_ALL": "C", "HOME": "/nonexistent", **kw.pop("env", {})}, **kw)
    return r.returncode, (r.stdout + r.stderr).strip()


def first(out, path):
    lines = [x for x in out.splitlines() if x.strip()]
    return (lines or ["it was refused without a reason"])[0].replace(path, os.path.basename(path))[:220]


def by_tool(*cmd):
    """A program that says no with its exit code."""
    def f(path, text, root):
        code, out = tool(*[path if x == "@" else x for x in cmd])
        return [first(out, path)] if code else []
    return f


def qml(path, text, root):
    _, out = tool("qmllint", "--json", "-", path)
    try:
        found = json.JSONDecoder().raw_decode(out, out.index("{"))[0]["files"][0]["warnings"]
    except (ValueError, LookupError):
        return ["qmllint could not read it"]
    return [f"line {w.get('line')}: {w['message']}" for w in found if w["id"] == "syntax"][:1]


def python(path, text, root):
    try:
        compile(text, path, "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as e:
        return [f"line {getattr(e, 'lineno', '?')}: {getattr(e, 'msg', e)}"]


def parsed(load):
    def f(path, text, root):
        try:
            load(text)
        except (ValueError, xml.etree.ElementTree.ParseError) as e:
            return [str(e)]
    return f


def spa(path, text, root):
    code, out = tool("spa-json-dump", path)
    return [next((x for x in out.splitlines() if "error" in x), "not valid").replace(path, os.path.basename(path))] if code else []


def unit(path, text, root):
    """Only what this file itself does wrong."""
    user = ["--user"] if "/systemd/user/" in path else []
    drop = re.search(r"/([^/]+)\.d/[^/]+\.conf$", path)
    name = drop[1] if drop else path
    if drop and root != "/":  # the unit may belong to another package
        return lines(text)
    if drop and "." not in name:
        return lines(text)
    code, out = tool("systemd-analyze", *user, "verify", "--man=no", "--recursive-errors=no", "--generators=no", re.sub(r"@(?=\.\w+$)", "@x", name) if drop else name,
                     env={"XDG_RUNTIME_DIR": tempfile.gettempdir()} if user else {})
    bad, base = [], os.path.basename(name)
    for x in out.splitlines():
        if m := re.search(r"Command (\S+) is not executable", x):
            if (base in x or base.replace("@", "@i") in x) and not os.access(root.rstrip("/") + m[1], os.X_OK) and (root == "/" or not os.path.exists(m[1])):
                bad.append(f"it starts {m[1]}, which is not there" if root == "/" else f"note:it starts {m[1]}, which is not on this computer")
        elif path in x and re.search(r"Unknown|Failed|Invalid|Missing|Assignment|not valid|bad", x):
            bad.append(x.split(path + ":", 1)[-1].strip())
        elif base in x and re.search(r"bad unit file setting|lacks|has more than one|not valid|Refusing", x):
            bad.append(x.strip())
    return bad[:3]


def lines(text):
    """Settings in sections: what every unit or drop-in has to look like."""
    section = more = False
    for n, x in enumerate(text.splitlines(), 1):
        if more or not x.strip() or x.lstrip()[0] in "#;":
            more = more and x.endswith("\\")
            continue
        if re.fullmatch(r"\[[^\[\]]+\]\s*", x):
            section = True
        elif not section or "=" not in x:
            return [f"line {n} is not a setting"]
        more = x.endswith("\\")
    return []


def launcher(path, text, root):
    if re.search(r"(?m)^Hidden=true\s*$", text):  # this is how an entry is switched off
        return []
    _, out = tool("desktop-file-validate", path)
    bad = [x.split(": ", 1)[-1] for x in out.splitlines() if ": error: " in x and '"DesktopNames"' not in x][:1]  # login screens use that one
    exe = re.search(r"(?m)^Exec=(?:env (?:\S+=\S+ )*)?\"?([^\s\"]+)", text)
    if exe and root == "/" and not (os.access(exe[1], os.X_OK) if "/" in exe[1] else shutil.which(exe[1], path="/usr/local/bin:/usr/bin")):
        if not re.search(r"/(\.local|home)/", exe[1]):
            bad.append(f"it starts {exe[1]}, which is not there")
    return bad


def pacman(path, text, root):
    _, out = tool("pacman-conf", "--config", path)
    bad = [x.split(": ", 2)[-1] for x in out.splitlines() if x.startswith(("warning:", "error:"))][:1]
    if not bad and path == "/etc/pacman.conf" and tool("pacman-conf", "--repo-list")[1].splitlines()[:1] != ["nexus"]:
        bad = ["our own packages must come first, or Arch's versions replace them"]
    return bad


def fstab(path, text, root):
    _, out = tool("findmnt", "--verify", "--tab-file", path)
    bad = [x.strip() for x in out.splitlines() if re.search(r"\[E\]|parse error at", x)]
    return bad[:2]


def pam(path, text, root):
    for n, x in enumerate(text.splitlines(), 1):
        if not x.strip() or x.lstrip().startswith(("#", "@")):
            continue
        m = re.match(r"\s*(-?)(auth|account|password|session)\s+(\[[^\]]+\]|\w+)\s+(\S+)", x)
        if not m or not m[3].startswith("[") and m[3] not in ("required", "requisite", "sufficient", "optional", "include", "substack"):
            return [f"line {n} is not understood"]
        if m[4].endswith(".so") and not m[1] and root == "/" and not os.path.exists(m[4] if "/" in m[4] else "/usr/lib/security/" + m[4]):
            return [f"line {n} needs {m[4]}, which is not there"]
    return []


def modules(path, text, root):
    bad = []
    for x in text.split("\n"):
        if x.strip() and x.strip()[0] not in "#;" and root == "/" and tool("modinfo", x.strip())[0]:
            bad.append(f"there is no driver called {x.strip()}")
    return bad[:3]


def sysctl(path, text, root):
    return [f"line {n} is not a setting" for n, x in enumerate(text.splitlines(), 1) if x.strip() and x.lstrip()[0] not in "#;" and not re.match(r"\s*-?[\w./*-]+\s*=", x) and not x.lstrip().startswith("-")][:1]


KINDS = [
    (r"/sudoers(\.d/[^/]+)?$", by_tool("visudo", "-cf", "@")),
    (r"/etc/pacman\.conf$", pacman), (r"/etc/fstab$", fstab), (r"/etc/pam\.d/[^/]+$", pam),
    (r"/polkit-1/rules\.d/", None),
    (r"/udev/rules\.d/[^/]+\.rules$", by_tool("udevadm", "verify", "--no-summary", "@")),
    (r"/systemd/(system|user)/.*\.(service|socket|timer|path|target|slice|mount|automount|scope)$", unit),
    (r"/systemd/(system|user)/[^/]+\.d/[^/]+\.conf$", unit),
    (r"/(pipewire|wireplumber)/.*\.conf$|/nexus/asteroids/echo-cancel\.conf$", spa),
    (r"/modules-load\.d/[^/]+\.conf$", modules), (r"/sysctl\.d/[^/]+\.conf$|/etc/sysctl\.conf$", sysctl),
    (r"\.lua$", by_tool("luac", "-p", "@")), (r"\.qml$", qml), (r"\.py$", python),
    (r"\.json$", parsed(json.loads)), (r"\.toml$", parsed(tomllib.loads)),
    (r"\.(xml|policy|svg)$|/dbus-1/.*\.conf$", parsed(xml.etree.ElementTree.fromstring)),
    (r"\.desktop$", launcher), (r"\.(sh|bash)$|/\.(bashrc|bash_profile|profile)$|/PKGBUILD$", by_tool("bash", "-n", "@")),
    (r"/systemd/.*\.conf(\.d/.*\.conf)?$", lambda path, text, root: lines(text)),
]
SHEBANG = [(r"^#!.*\bpython", python), (r"^#!.*\b(ba)?sh\b", by_tool("bash", "-n", "@"))]


def kind(path, text):
    return next((f for rx, f in KINDS if re.search(rx, path)), None) or next((f for rx, f in SHEBANG if re.match(rx, text)), None)


def one(path, before=None, root="/", repair=True):
    """path: where it belongs. before: a copy from before the change. root: where the file tree lies."""
    real, out = root.rstrip("/") + path, []
    add = lambda text, level="FAIL": out.append((level, path, text))
    if repair and rules.locked(path):
        add("this file protects the phone, and a repair may not change it")
    try:
        s = os.lstat(real)
    except FileNotFoundError:
        if repair and re.fullmatch(LIFE, path):
            add("the phone needs this file, and it is gone")
        return out
    if stat.S_ISLNK(s.st_mode):
        if repair and re.search(r"^/etc/(sudoers\.d|pam\.d|polkit-1/rules\.d|systemd/sleep\.conf\.d|ssh)/", path):
            add("a symlink is not allowed in a security-critical folder")
            return out
        if not os.path.exists(real) and not os.readlink(real).startswith("/") and root == "/":
            add("it points to something that is not there")
        return out
    if not stat.S_ISREG(s.st_mode):
        return out
    if path.startswith("/etc/") and s.st_mode & 0o002:
        add("everybody may write to it")
    if s.st_size > BIG:
        return out
    try:
        with open(real, "rb") as f:
            data = f.read()
        old = b""
        if before and os.path.isfile(before):
            with open(before, "rb") as f:
                old = f.read()
    except OSError as e:
        add(f"not checked: {e.strerror}", "note")
        return out
    if old.strip() and not data.strip():
        add("it is empty now, and was not before")
        return out
    try:
        text, was = data.decode(), old.decode()
    except UnicodeDecodeError:
        return out
    for why in rules.settings(path, text, was):
        add(why)
    f = kind(path, text)
    if not f or not text.strip():
        return out
    try:
        for why in f(real, text, root) or []:
            add(why.removeprefix("note:"), "note" if why.startswith("note:") else "FAIL")
    except Missing as e:
        add(f"not checked: {e} is not installed", "note")
    except (OSError, subprocess.TimeoutExpired) as e:
        add(f"not checked: {e}", "note")
    return out


def screen(paths, home=None):
    """Hyprland's own look at its settings, all files together. Starts nothing on the screen."""
    if not any("/hypr/" in p and p.endswith(".lua") for p in paths):
        return []
    main = next((m for m in ("/usr/share/nexus/hypr/hyprland.lua", (home or os.path.expanduser("~")) + "/.config/hypr/hyprland.lua") if os.path.exists(m)), None)
    if not main:
        return []
    try:
        with tempfile.TemporaryDirectory() as run:
            code, out = tool("Hyprland", "--verify-config", "--config", main, env={"HOME": home or os.path.expanduser("~"), "XDG_RUNTIME_DIR": run})
    except (Missing, OSError, subprocess.TimeoutExpired) as e:
        return [("note", main, f"not checked: {e}")]
    if "config ok" in out.lower():
        return []
    return [("FAIL", main, "the screen's settings have an error: " + next((x for x in out.splitlines() if "error" in x.lower()), out[-200:] or f"code {code}")[:220])]


def judge(changes):
    """changes: [(path, copy from before or None)], on the running phone."""
    out, real = [], False
    for path, before in changes:
        out += one(path, before)
        real = real or differs(path, before)
    if os.geteuid():
        out += screen([p for p, _ in changes])
    if os.geteuid() == 0 and any(p.startswith("/etc/ssh/") for p, _ in changes):
        try:
            code, text = tool("/usr/bin/sshd", "-t")
            out += [("FAIL", "/etc/ssh", first(text, ""))] if code else []
        except Missing:
            out.append(("note", "/etc/ssh", "not checked: sshd is not installed"))
    if changes and not real:
        out.append(("note", changes[0][0], "only comments or empty lines changed, so nothing works differently"))
    return out


def differs(path, before):
    try:
        with open(path, encoding="utf-8") as f:
            now = f.read()
        with open(before or "/dev/null", encoding="utf-8") as f:
            return rules.plain(path, now) != rules.plain(path, f.read())
    except (OSError, ValueError):
        return True


def package(file):
    """Look into a package without installing it."""
    with tempfile.TemporaryDirectory(prefix="nexus-check-") as t:
        code, out = tool("bsdtar", "-xf", os.path.abspath(file), "-C", t, "--no-same-owner", timeout=300)
        if code and not os.path.exists(t + "/.PKGINFO"):
            return [("FAIL", file, "it is not a package: " + first(out, file))]
        found = []
        if os.path.exists(t + "/.INSTALL"):
            code, text = tool("bash", "-n", t + "/.INSTALL")
            found += [("FAIL", ".INSTALL", first(text, t))] if code else []
        for d, dirs, names in os.walk(t):
            if d == t:
                names = []
            for n in names:
                p = f"{d}/{n}"[len(t):]
                if not re.match(r"/usr/(share/(doc|licenses|man|icons)|lib/modules|include|src)/", p):
                    found += one(p, root=t, repair=False)
                if p.startswith(("/home/", "/run/", "/tmp/", "/var/tmp/", "/dev/", "/proc/", "/sys/")):
                    found.append(("FAIL", p, "a package may not put anything there"))
        return [(level, p, text.replace(t, "")) for level, p, text in found]
