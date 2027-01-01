# SPDX-License-Identifier: MIT
"""Is the screen stuck? Runs once after the power button was pressed, which is what everybody does when nothing moves.
If a program does not answer, it writes down where it hangs, because after a forced restart nobody can tell any more."""
import glob
import json
import os
import re
import signal
import socket
import subprocess
import time

from perfguard import session

FOLDER = "/var/lib/faultguard/stuck"
SHELL = "/usr/share/nexus/shell"
TRIES, WAIT, KEEP = 3, 4, 10
MARK = "STUCK "
WAITING = re.compile(r"^(\w*poll\w*|ioctl|syscall|read|write|select|nanosleep|clock_nanosleep\w*|sched_yield|futex\w*|abort|raise|_*pthread_\w+|_*lll_lock_wait\w*|__\w+)$")


def read(path, size=4000):
    try:
        with open(path, errors="replace") as f:
            return f.read(size).strip()
    except OSError:
        return ""


def run(cmd, wait, **kw):
    """What a command prints; None if it did not finish in time."""
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=wait, cwd="/", **kw).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return ""


def compositor(path, wait=WAIT):
    """True: it answers. False: it is silent. None: it is not running, which is another fault."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(wait)
    try:
        s.connect(path)
        s.sendall(b"/splash")
        return bool(s.recv(64)) or None
    except (TimeoutError, BlockingIOError):
        return False
    except OSError:
        return None
    finally:
        s.close()


def screens(who, env, wait=WAIT):
    """The same for the home screen, the lock screen and the bars, which are one program."""
    text = run(["quickshell", "ipc", "-p", SHELL, "call", "nexus", "status"], wait, env=env, **who)
    return False if text is None else True if '"screen"' in text else None


def silent(ask, tries=TRIES):
    """Only if it never answers. One that is starting or busy for a moment is not stuck."""
    return all(ask() is False for _ in range(tries))


def place(trace):
    """The first function of the main thread that says something."""
    main = re.split(r"(?m)^TID ", trace)
    for m in re.finditer(r"(?m)^#\d+\s+0x[0-9a-f]+(?: - \d+)?[ \t]+(\S.*)$", main[1] if len(main) > 1 else ""):
        name = m[1].split("(")[0].strip()
        if not WAITING.match(name):
            return name[:80]
    return ""


def ticks(pid):
    row = read(f"/proc/{pid}/stat").rpartition(")")[2].split()
    return int(row[11]) + int(row[12]) if len(row) > 12 else 0


def threads(pid):
    out = []
    for t in sorted(glob.glob(f"/proc/{pid}/task/*"), key=lambda p: int(p.rsplit("/", 1)[1])):
        stack = [re.sub(r"^\[<0>\] |\+0x.*$", "", x) for x in read(t + "/stack").splitlines()][:6]
        state = read(t + "/stat").rpartition(")")[2].split()[:1]
        out.append(f"{t.rsplit('/', 1)[1]} {read(t + '/comm')} {''.join(state)} in {' < '.join(stack) or read(t + '/wchan') or '?'}")
    return out


def blocked():
    """Everything that waits for hardware and cannot be interrupted."""
    out = []
    for d in glob.glob("/proc/[0-9]*"):
        if read(d + "/stat").rpartition(")")[2].split()[:1] == ["D"]:
            out.append(f"{d[6:]} {read(d + '/comm')} in {read(d + '/wchan') or '?'}")
    return out


def pid_of(name, uid, words=""):
    for d in glob.glob("/proc/[0-9]*"):
        try:
            if read(d + "/comm") == name and os.stat(d).st_uid == uid:
                line = read(d + "/cmdline").split("\0")
                if "ipc" not in line and (not words or words in line):
                    return int(d[6:])
        except OSError:
            pass
    return 0


def evidence(name, pid, others=()):
    """(short, full, place): a few lines for the case, everything for the file."""
    a = ticks(pid)
    time.sleep(1)
    busy = (ticks(pid) - a) * 100 // os.sysconf("SC_CLK_TCK")
    trace = run(["eu-stack", "-p", str(pid)], 10) or ""
    where, rows = place(trace), threads(pid)
    short = [f"{name} did not answer for {TRIES * WAIT} seconds after the power button was pressed.", f"It used {busy}% of a processor core meanwhile.", "Main thread: " + (rows[0] if rows else "gone")]
    main = re.split(r"(?m)^TID ", trace)
    short += main[1].splitlines()[1:13] if len(main) > 1 else []
    stuck = blocked()
    if stuck:
        short += ["Waiting for hardware:"] + stuck[:6]
    full = short + ["", "== threads", *rows, "", "== all waiting for hardware", *stuck, "", "== trace", trace]
    for p in others:
        full += ["", f"== {read(f'/proc/{p}/comm')}", *threads(p)]
    for p in ("/proc/pressure/cpu", "/proc/pressure/memory", "/proc/pressure/io", "/proc/loadavg", *sorted(glob.glob("/sys/class/devfreq/*/cur_freq")), *glob.glob("/sys/class/devcoredump/*/failing_device")):
        full += ["", "== " + p, read(p)]
    full += ["", "== memory", read("/proc/meminfo", 400), "", "== kernel"]
    full += [x for x in (run(["dmesg"], 5) or "").splitlines() if "audit" not in x][-60:]
    return short, full, where


def keep(lines, folder=FOLDER):
    """On the storage at once: the next thing may be a forced restart."""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = f"{folder}/{time.strftime('%Y%m%d-%H%M%S')}.txt"
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
    for old in sorted(glob.glob(folder + "/*.txt"))[:-KEEP]:
        os.unlink(old)
    return path


def tell(name, where, text):
    print(MARK + json.dumps({"name": name, "frame": where, "text": text[:20]}), flush=True)
    run(["journalctl", "--sync"], 5)


def end(pid):
    """Close the stuck screens. nexus-shell starts them again, and a locked phone stays locked."""
    for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 2)):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            return
        t = time.monotonic() + wait
        while time.monotonic() < t:
            if not os.path.exists(f"/proc/{pid}"):
                return
            time.sleep(.1)


def main():
    time.sleep(2)
    who = session.find()
    if not who:
        return
    uid, gid, home = who
    base = f"/run/user/{uid}"
    path = session.Session(*who)._socket()
    if not path:
        return
    folder = os.path.dirname(path)
    shell = pid_of("quickshell", uid, SHELL)
    if silent(lambda: compositor(path)):
        pid = pid_of("Hyprland", uid)
        if pid:
            short, full, where = evidence("Hyprland", pid, [shell] if shell else [])
            keep(full)
            tell("Hyprland", where, short)
        return
    display = (read(folder + "/hyprland.lock").splitlines() + ["", ""])[1]
    env = {"PATH": "/usr/bin", "HOME": home, "LC_ALL": "C", "XDG_RUNTIME_DIR": base, "WAYLAND_DISPLAY": display, "HYPRLAND_INSTANCE_SIGNATURE": os.path.basename(folder)}
    ask = lambda: screens({"user": uid, "group": gid, "extra_groups": []}, env)
    if shell and silent(ask) and pid_of("quickshell", uid, SHELL) == shell:
        short, full, where = evidence("quickshell", shell, [])
        keep(full)
        end(shell)
        for _ in range(20):  # the new one shows the notification
            time.sleep(1)
            if ask():
                break
        tell("quickshell", where, short)
