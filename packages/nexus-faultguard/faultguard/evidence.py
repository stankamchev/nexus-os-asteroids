# SPDX-License-Identifier: MIT
"""What a case needs to be understood. Everything here only reads."""
import asyncio
import os
import re

from .journal import SCREEN

CORE_PROGRAMS = ("/usr/bin/Hyprland", "/usr/bin/quickshell", "/usr/bin/wireplumber", "/usr/bin/pipewire", "/usr/bin/ModemManager", "/usr/bin/NetworkManager",
                 "/usr/bin/hexagonrpcd", "/usr/bin/rmtfs", "/usr/bin/sshd", "/usr/bin/foot", "/usr/bin/Xwayland", "/usr/bin/waydroid")
NOBODY = 65534


async def output(*cmd, timeout=10, nobody=False):
    """What a command prints, errors included, or '' if it does not work out."""
    extra = {"user": NOBODY, "group": NOBODY, "extra_groups": []} if nobody and os.geteuid() == 0 else {}
    try:
        p = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                 env={"PATH": "/usr/bin", "LC_ALL": "C"}, cwd="/", **extra)
    except OSError:
        return ""
    try:
        return (await asyncio.wait_for(p.communicate(), timeout))[0].decode("utf-8", "replace")
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return ""


def altered(text):
    """Files below /usr that are not what the package installed. Settings in /etc may differ."""
    out = []
    for line in text.splitlines():
        m = re.match(r"(?:warning|error): [^:]+: (/\S+) \((.+)\)", line)
        if m and m[1].startswith("/usr/") and not re.search(r"Modification time mismatch|Permissions|[GU]ID mismatch", m[2]) and m[1] not in out:
            out.append(m[1])
    return out


def missing(text):
    return sorted(set(re.findall(r"(?m)^\s*(\S+) => not found", text)))


def changes(log, name=None, limit=10):
    """Recent package changes: those of this package first, then the last one of each other."""
    rows = [x for x in log.splitlines() if re.search(r"\[ALPM\] (?:upgraded|installed|removed|downgraded|reinstalled) ", x)]
    own = [x for x in rows if name and re.search(rf"\] \w+ {re.escape(name)} \(", x)][-5:]
    newest = {x.split()[3]: x for x in rows if len(x.split()) > 3 and x.split()[3] != name}
    return own + sorted(newest.values())[-(limit - len(own)):]


def last_transaction(log):
    """Packages of the newest transaction."""
    return sorted(set(re.findall(r"\[ALPM\] (?:upgraded|installed|downgraded|reinstalled) (\S+) \(", log.rpartition("transaction started")[2])))


def pacman_log(fs, size=200_000):
    return (fs.read("/var/log/pacman.log") or "")[-size:]


async def package(fs, exe, run=output):
    """Who owns a program, and whether its files are intact."""
    if not exe.startswith("/"):
        return None
    m = re.search(r"is owned by (\S+) (\S+)", await run("pacman", "-Qo", exe))
    if not m:
        return None
    files, libs = await asyncio.gather(run("pacman", "-Qkk", m[1], timeout=30), run("ldd", exe, nobody=True))
    return {"name": m[1], "version": m[2], "altered": altered(files)[:20], "missing": missing(libs), "history": changes(pacman_log(fs), m[1])}


async def log_lines(f, run=output):
    """The log around the fault, of whoever had it. Found by place, because the clock jumps while the phone starts."""
    place, unit = f.get("cursor"), f.get("journal") or f["unit"]
    if not place:
        return []
    read = lambda n, *match: run("journalctl", "--no-pager", "-q", "-o", "short-iso", "--no-hostname", "--cursor=" + place, *n, *match)
    if f["layer"] == "KERNEL" or f["android"]:
        before, after = await asyncio.gather(read(("-r", "-n", "8"), "-k"), read(("-n", "+70"), "-k"))
        text = before.splitlines()[:0:-1] + after.splitlines()
        text = [x for x in text if not re.search(r"kernel: (?:(?:x\d+|sp|pstate|lr)\s*:|Code:|Hardware name|Tainted:)", x)]
        end = next((i for i, x in enumerate(text) if "end trace" in x), None)
        text = text[:end] if end else text[:40]
    else:
        if f["layer"] == "HYPR":
            match = ["_SYSTEMD_USER_UNIT=" + SCREEN]
        elif re.fullmatch(r"[\w@.\\:-]+\.(service|scope|timer|socket|mount)", unit):
            match = ["_SYSTEMD_UNIT=" + unit, "+", "_SYSTEMD_USER_UNIT=" + unit, "+", "UNIT=" + unit, "+", "USER_UNIT=" + unit]
        else:
            return []
        text = (await read(("-r", "-n", "60"), *match)).splitlines()[::-1]
    return [x[:300] for x in text if "audit: type=" not in x and not re.match(r"\s+#\d+ +0x|\s*(Stack trace.*|ELF object.*)?$", x)][-45:]


async def audit(fs, run=output, changed=()):
    """Silent damage after updates: [(name, code, severity, title, why, lines)]. Fast enough to run after each one."""
    out = []
    release = (fs.read("/proc/sys/kernel/osrelease") or "").strip()
    if release and not fs.glob(f"/usr/lib/modules/{release}/modules.dep*"):
        out.append(("linux", "modules", "CRIT", "The running kernel has no modules", "Drivers can't be loaded any more until the phone is restarted or the matching modules are back.",
                    [f"running: {release}", "installed: " + ", ".join(os.path.basename(x) for x in fs.glob("/usr/lib/modules/*"))]))
    programs = [p for p in CORE_PROGRAMS if os.path.exists(fs.path(p))]
    for p, text in zip(programs, await asyncio.gather(*(run("ldd", p, nobody=True) for p in programs))):
        if libs := missing(text):
            out.append((os.path.basename(p), "libraries", "CRIT", f"{os.path.basename(p)} misses a library", "It will not start the next time, because an update removed or replaced something it needs.", libs))
    for name in list(changed)[:40]:
        if files := altered(await run("pacman", "-Qkk", name, timeout=60)):
            out.append((name, "files", "ERR", f"{name} is damaged", "Right after its installation some of its files are not what the package contains.", files[:20]))
    return out


async def leftovers(run=output):
    """New default settings an update put beside the changed ones. Good to know, but no fault."""
    return [x for x in (await run("find", "/etc", "/usr/share", "-xdev", "-name", "*.pacnew")).splitlines() if x.startswith("/") and x.endswith(".pacnew")]
