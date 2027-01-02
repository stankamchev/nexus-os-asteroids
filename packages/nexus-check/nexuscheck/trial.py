# SPDX-License-Identifier: MIT
"""A change is on trial until the fixed rules and the screen have both said yes.

The administrator's part: a mark lies in the folder of the repair while it is on trial, and this program
holds a lock there. A second service waits for that lock. If this program ends before the mark is gone,
because the screen took its window along or somebody closed it, the service puts the change back. After a
forced restart `recover` does the same. Whoever has the lock is the only one that may put back.
The owner's part: `guard` runs beside an open repair and puts it back if the screen stops answering."""
import contextlib
import fcntl
import glob
import json
import os
import shutil
import signal
import subprocess
import sys

from . import files, health, phone, repair

LOCK = "/run/nexus-check.lock"
DB = "/var/lib/pacman/db.lck"
BUSY = 75
LATER = "Another change is being made right now. Try again in a minute."
LIMIT = 30


def take(path, wait=False):
    """A lock that ends with this program, or None."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        return fd
    except OSError:
        os.close(fd)


def installing():
    """pacman keeps its lock file open while it works. One that nobody has open was left by a crash."""
    if not os.path.exists(DB):
        return False
    for f in glob.iglob("/proc/[0-9]*/fd/*"):
        with contextlib.suppress(OSError):
            if os.readlink(f) == DB:
                return True
    return False


def busy():
    """For the owner, who can't open the lock: is an administrator change on trial?"""
    with contextlib.suppress(OSError):
        s = os.stat(LOCK)
        target = f"{os.major(s.st_dev):02x}:{os.minor(s.st_dev):02x}:{s.st_ino}"
        with open("/proc/locks") as f:
            return any("FLOCK" in x and x.split()[-3] == target for x in f if "->" not in x)
    return False


def born(pid):
    """Tells a process from a later one with the same number."""
    with contextlib.suppress(OSError, IndexError):
        with open(f"/proc/{pid}/stat") as f:
            row = f.read().rpartition(")")[2].split()
        return row[19] if row[0] != "Z" else ""
    return ""


def flush(folder):
    fd = os.open(folder, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)


def mark(folder, had=(), pid=0):
    """On trial from here. On the storage at once: the next thing may be a forced restart."""
    new = folder + "/pending.new"
    with open(new, "w") as f:
        json.dump({"had": sorted(had), "pid": pid, "born": born(pid) if pid else ""}, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(new, folder + "/pending")
    flush(folder)


def unmark(folder):
    with contextlib.suppress(FileNotFoundError):
        os.unlink(folder + "/pending")
    flush(folder)


def pending():
    return sorted(os.path.dirname(p) for p in glob.glob(glob.escape(repair.ROOT) + "/*/pending"))


def tidy(folder):
    """Nothing stays that could be undone twice."""
    if os.path.exists(folder + "/pending"):
        return
    m = repair.read(folder)
    if not m or m["state"] == "open" or m.get("failed"):
        return  # the only copies of something
    if os.path.basename(folder).startswith("try-") or m["state"] == "undone" or not m["files"] and not m["packages"]:
        shutil.rmtree(folder, ignore_errors=True)


def arm(folder):
    """The second service. Not a child of this program, so it outlives the window."""
    try:
        r = subprocess.run(["systemd-run", "--quiet", "--collect", "--unit=nexus-check-" + os.path.basename(folder), "/usr/bin/nexus-check", "as-root", "watch", folder],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def put_back(folder):
    """Packages and files as they were. Can be repeated if it was cut off. Returns what did not work."""
    m = repair.finish(folder, repair.packages())
    os.sync()
    left = [] if m else [("the change", "the notes about it can't be read")]
    if m and m["state"] == "done":
        left = repair.put_back_packages(m["packages"]) + [x for x in repair.undo(folder) if x[1]]
    os.sync()
    subprocess.call(["systemctl", "daemon-reload"])
    return left


def wait_install(seconds=600):
    """Wait until pacman is not running. Never interrupt an installation."""
    for _ in range(seconds):
        if not installing():
            return True
        health.sleep(1)
    return not installing()


def _stop_group(pid, alive, term_wait=5):
    """End a command's process group, but never while pacman is installing."""
    for sig, secs in ((signal.SIGTERM, term_wait), (signal.SIGKILL, 2)):
        if not wait_install() or not alive():
            return
        with contextlib.suppress(OSError):
            os.killpg(pid, sig)
        with contextlib.suppress(OSError):
            os.kill(pid, sig)
        for _ in range(secs):
            if not alive():
                return
            health.sleep(1)


def attempt(folder, command, paths=()):
    """Run it and look at the result. Returns its exit code, or BAD once everything is put back."""
    had, was = health.before(), phone.look()
    os.makedirs(folder, mode=0o700)
    lock = take(folder + "/runner")
    repair.keep(folder, repair.SYSTEM + [os.path.normpath(p) for p in paths], repair.packages())
    os.sync()
    mark(folder, had)
    if not arm(folder):
        print("note: no second service could be started, so nobody else puts this back if this window ends early")
    sys.stdout.flush()
    p, screen, noted = None, False, False

    def note_pacman():
        nonlocal noted
        if not noted and installing():
            noted = True
            with contextlib.suppress(OSError):
                print("\npacman is still working; waiting for it to finish before putting anything back.", flush=True)

    try:
        p = subprocess.Popen(["bash", "-c", command], umask=0o022, cwd="/", start_new_session=True)
        mark(folder, had, p.pid)
        code = p.wait()
        found = repair.changed(folder)
        m = repair.finish(folder, repair.packages())
        os.sync()  # a frozen screen makes people force a restart
        now = phone.look()
        bad = [x[1:] for x in files.judge(found) + phone.compare(was, {**now, "before": {}, "failed": []}) if x[0] == "FAIL"]
        if not bad and had and (m["files"] or m["packages"]):
            print(f"\nNow the screen has to answer, for up to {LIMIT} seconds. If this window closes before that, the change is put back.", flush=True)
            bad = [("the screen", health.WHY[x]) for x in health.wait(had, LIMIT)]
            screen = bool(bad)
    except KeyboardInterrupt:
        note_pacman()
        if p and p.poll() is None:
            _stop_group(p.pid, lambda: p.poll() is None, term_wait=10)
        bad = [("the command", "it was interrupted")]
    if not bad:
        if not had:
            print("note: the screen did not answer before this change either, so it was not judged by it")
        unmark(folder)
        os.close(lock)
        return code
    note_pacman()
    if wait_install() and p and p.poll() is None:
        _stop_group(p.pid, lambda: p.poll() is None, term_wait=10)
    if installing() or (p and p.poll() is None):
        msg = (
            "pacman is still running; leaving the undo pending. The watch service will wait up to 10 more minutes, otherwise the next administrator step or a restart will put things back."
            if installing() else
            "the command is still running; leaving the undo pending. The watch service will try to finish it, otherwise the next administrator step or a restart will put things back."
        )
        with contextlib.suppress(OSError):
            print("\n" + msg, flush=True)
        os.close(lock)
        return repair.BAD
    left = put_back(folder)  # first, because printing fails if the window is gone
    unmark(folder)
    if screen:
        health.mend(had)
    with contextlib.suppress(OSError):
        print("\nThe check refused this change:")
        for where, why in bad:
            print(f"- {where}: {why}")
        for where, why in left:
            print(f"- not put back: {where}: {why}")
        print("Everything it changed in the settings is back as it was. Find another way." if not left else "Not everything could be put back. Tell the owner.", flush=True)
    if screen:
        health.tell("The screen stopped answering after a repair, so the old settings are back.", 3)
    os.close(lock)
    return repair.BAD


def settle(folder, lone=True):
    """Put back what is still on trial. Only for whoever holds the lock of that folder. Returns what answered before the change, or None if there is nothing."""
    try:
        with open(folder + "/pending") as f:
            m = json.load(f)
    except (OSError, ValueError):
        m = {}
    if not os.path.exists(folder + "/pending"):
        return None
    running = lambda: lone and m.get("born") and born(m["pid"]) == m["born"]
    if wait_install():
        for _ in range(60):
            if not running():
                break
            health.sleep(1)
        if running():
            _stop_group(m["pid"], running)
        if not running() and installing():
            wait_install()
    if installing() or running():
        why = "pacman is still running" if installing() else "the command is still running"
        print(f"{os.path.basename(folder)}: {why}, leaving undo pending", flush=True)
        return None
    for where, why in (left := put_back(folder)):
        print(f"not put back: {where}: {why}")
    print(f"{os.path.basename(folder)}: " + ("put back, but not everything" if left else "put back"), flush=True)
    unmark(folder)
    tidy(folder)
    return set(m.get("had", ()))


def watch(folder):
    """The second service: nothing to do unless the first one ended too early."""
    try:
        lock = take(folder + "/runner", wait=True)
    except OSError:  # tidied up: it is over
        return 0
    if not os.path.exists(folder + "/pending"):  # passed; the next change may have begun, so leave its lock alone
        os.close(lock)
        return 0
    one = take(LOCK, wait=True)
    had = settle(folder)
    if had is not None:
        health.mend(had)
        health.tell("A repair ended before its test was over, so the old settings are back.")
    os.close(one)
    os.close(lock)
    return 0


def leftovers(boot=False):
    """Changes on trial that nobody holds any more. False if somebody does."""
    for folder in pending():
        lock = take(folder + "/runner")
        if lock is None:
            return False
        had = settle(folder, lone=not boot)
        os.close(lock)
        if had is None and os.path.exists(folder + "/pending"):
            return False
    return True


def recover():
    """At the start of the phone: nothing that was still on trial survives a crash or a forced restart."""
    if pending() and os.path.exists(DB) and not installing():
        os.unlink(DB)  # left by the crash; without this the old packages can't come back
    leftovers(boot=True)
    return 0


def as_root(argv):
    """run CASE COMMAND [PATH...] | undo CASE | try COMMAND, and for the services: watch FOLDER | recover. CASE: 12 of FAULT_GUARD, p12 of PERF_GUARD"""
    if not argv:
        return 2
    what = argv[0]
    os.umask(0o077)
    os.makedirs(repair.ROOT, mode=0o700, exist_ok=True)
    if what == "watch":
        if len(argv) < 2:
            return 2
        real_root = os.path.realpath(repair.ROOT)
        real_folder = os.path.realpath(argv[1])
        if not real_folder.startswith(real_root + "/"):
            return 126
        return watch(real_folder)
    one = take(LOCK)
    if one is None or what != "recover" and (installing() or not leftovers()):
        if one is not None:
            os.close(one)
        print(LATER)
        return BUSY
    try:
        if what == "recover":
            return recover()
        if what == "try":  # nobody asks for it back later
            if len(argv) < 2:
                return 2
            return run(f"{repair.ROOT}/try-{repair.time.time_ns()}", argv[1])
        if len(argv) < 2:
            return 2
        case, name = argv[1], repair.tag(argv[1])
        if what == "undo":
            return undo(case)
        if len(argv) < 3:
            return 2
        for p in argv[3:]:
            if not repair.trusted(p):
                print(f"{p} can't be backed up safely as administrator. Nothing was run.")
                return 126
        if name.startswith("perf-"):
            forget("perf-")
        return run(f"{repair.ROOT}/{name}-{repair.time.time_ns()}", argv[2], argv[3:])
    finally:
        os.close(one)


def forget(kind, most=40):
    """The oldest copies of PERF_GUARD, which can't clean up here itself. FAULT_GUARD removes its own."""
    old = [f for f in glob.glob(f"{glob.escape(repair.ROOT)}/{kind}*") if not os.path.exists(f + "/pending")]
    for f in sorted(old, key=lambda f: int(f.rpartition("-")[2]))[:-most]:
        shutil.rmtree(f, ignore_errors=True)


def run(folder, command, paths=()):
    code = attempt(folder, command, paths)  # if this fails halfway, the mark stays for the second service
    tidy(folder)
    return code


def undo(case):
    failed = 0
    for folder in reversed(repair.steps(case)):
        m = repair.read(folder)
        if m and m["state"] == "done":
            bad = repair.put_back_packages(m["packages"])
            for path, why in repair.undo(folder):
                print(path + ": " + (why or "put back"))
                failed += bool(why)
            for name, why in bad:
                print(f"{name}: {why}")
            failed += len(bad)
    subprocess.call(["systemctl", "daemon-reload"])
    return 1 if failed else 0


# The owner's own settings ----------------------------------------------------

def stamp(roots):
    """Changes when one of the files does. Cheap: it reads none of them."""
    out = []
    for p in repair.files(roots):
        with contextlib.suppress(OSError):
            s = os.lstat(p)
            out.append((p, s.st_mtime_ns, s.st_size, s.st_ino))
    return sorted(out)


def guard(folder, every=5, proven=60, most=7200):
    """Runs while a repair is open. Asks the screen only after a file changed, until it has answered for a minute."""
    try:
        lock = take(folder + "/guard")
    except OSError:
        return 0
    if lock is None:
        return 0  # one is enough
    this = (repair.read(folder) or {}).get("t")  # a new attempt in the same folder has a guard of its own
    opened = lambda: (m := repair.read(folder) or {}).get("state") == "open" and m["t"] == this
    if not opened():
        return 0
    had, known = health.before(), stamp(repair.read(folder)["roots"])
    end, bad, good = health.now() + most, None, None
    while had and health.now() < end:
        health.sleep(every)
        if not opened():
            break
        if busy() or stamp(repair.read(folder)["roots"]) == known:  # never two judges at once
            bad = good = None
            continue
        t = health.now()
        if had <= health.alive():
            bad, good = None, good or t
            if t - good >= proven:
                known, good = stamp(repair.read(folder)["roots"]), None
            continue
        bad, good = bad or t, None
        if t - bad >= LIMIT and opened() and not busy():
            if repair.changed(folder):
                this = start_again(folder, had)
            known, bad = stamp(repair.read(folder)["roots"]), None
    os.close(lock)
    return 0


def start_again(folder, had):
    """Put the owner's part back and leave the repair open, with fresh copies, so that the agent can try something else."""
    m = repair.read(folder)
    back = repair.undo(folder)
    if any("/systemd/" in p for p, _ in back):
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
    health.mend(had)
    for x in ("before", "after"):
        shutil.rmtree(f"{folder}/{x}", ignore_errors=True)
    os.unlink(folder + "/repair.json")
    new = repair.keep(folder, m["roots"])
    new["commands"], new["why"] = m.get("commands", []), "the screen stopped answering for half a minute, so the change was put back"
    repair.write(folder + "/repair.json", new)
    health.tell("The screen stopped answering after a repair, so your old settings are back." + (" Not every file could be put back." if any(w for _, w in back) else ""))
    return new["t"]
