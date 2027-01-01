# SPDX-License-Identifier: MIT
"""Every process, cheaply: one held-open stat file each, details only for those that ran."""
import os
import re

HZ = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
WARN, HIGH = 25, 60

# Never throttled: without these the phone has no screen, radio, sound, sensors or way in.
CRITICAL = {
    "systemd", "systemd-logind", "systemd-udevd", "systemd-journald", "systemd-networkd", "systemd-resolved",
    "systemd-userdbd", "systemd-timesyncd", "init", "dbus-broker", "dbus-broker-launch", "dbus-daemon", "Hyprland",
    "start-hyprland", "uwsm", "quickshell", "qs", "nexus-osk", "nexus-shell", "hexagonrpcd", "ModemManager", "rmtfs",
    "tqftpserv", "pd-mapper", "qrtr-ns", "imsd", "NetworkManager", "wpa_supplicant", "iwd", "bluetoothd", "pipewire",
    "pipewire-pulse", "wireplumber", "sshd", "polkitd", "perfguardd", "agetty", "login", "asteroids-modem",
}
SHELLS = {"python", "python3", "node", "bash", "sh", "perl", "bun", "deno"}
LAUNCHERS = {"asteroids-hyprland-watchdog", "Hyprland", "start-hyprland", "systemd", "uwsm", "sh", "bash", "init", "runuser", "su", "sudo"}


def parse_stat(raw):
    """(comm, state, ppid, majflt, ticks, threads, start, rss_pages)"""
    a, b = raw.index("("), raw.rindex(")")
    f = raw[b + 2:].split()
    return raw[a + 1:b], f[0], int(f[1]), int(f[9]), int(f[11]) + int(f[12]), int(f[17]), int(f[19]), int(f[21])


def unit_of(cgroup):
    """cgroup v2 path -> the unit a person would recognise"""
    path = (cgroup or "").strip().rpartition("::")[2]
    parts = [re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m[1], 16)), p) for p in path.split("/") if p]
    for p in parts:
        if p.startswith(("lxc.payload.", "lxc.monitor.")):
            return "waydroid.slice"
    for p in reversed(parts):
        if p.endswith((".service", ".scope")) and not p.startswith("user@"):
            return p
    return next((p for p in reversed(parts) if p.endswith(".slice") or p.startswith("user@")), "kernel")


def display_name(comm, cmdline):
    """Scripts go by their own name, not by their interpreter's."""
    argv = [a for a in (cmdline or "").split("\0") if a]
    if not argv:
        return comm
    base = os.path.basename(argv[0].split(" ")[0]).lstrip("-")
    if base in ("qs", "quickshell") and "-p" in argv[:-1]:  # each is some program's screen
        parts = [x for x in argv[argv.index("-p") + 1].split("/") if x not in ("", "shell", "quickshell", "shell.qml")]
        return (parts[-1] if parts else base) + "-ui"
    if re.sub(r"[\d.]+$", "", base) in SHELLS:
        for a in argv[1:]:
            if a == "-c":
                break
            if not a.startswith("-"):
                return os.path.basename(a.rstrip("/")) or comm
        return base
    return base if base.startswith(comm[:15]) else comm


def impact(cpu=0.0, io=0.0, wake=0.0, gpu=0.0, rss_gb=0.0, dstate=0.0, faults=0.0):
    """0-100, from fixed weights: how much this slows the phone down or drains it.
    cpu and gpu in % (cpu of one core), io in MB/s, wake in switches/s, dstate as a share of time."""
    s = (0.5 * cpu + min(40, 2 * io) + min(30, wake / 25) + 0.4 * gpu
         + min(20, 10 * max(0.0, rss_gb - 1)) + 25 * dstate + min(10, faults / 10))
    return round(min(100.0, s), 1)


def level(score):
    return "IMPACT: HIGH" if score >= HIGH else "WARN" if score >= WARN else "OK"


class Proc:
    __slots__ = ("pid", "fd", "raw", "comm", "name", "state", "ppid", "ticks", "majflt", "threads", "start", "rss",
                 "unit", "kernel", "at", "cpu", "faults", "io_prev", "io_at", "io", "wake_prev", "wake_at", "wake",
                 "blocked", "gpu_prev", "gpu_at", "gpu", "gpu_files", "cgroup", "pages")

    def __init__(self, pid, fd):
        self.pid, self.fd, self.raw = pid, fd, None
        self.comm = self.name = self.unit = self.cgroup = ""
        self.state, self.kernel = "S", False
        self.ppid = self.ticks = self.majflt = self.threads = self.start = self.rss = self.pages = 0
        self.cpu = self.faults = self.io = self.wake = self.blocked = self.gpu = 0.0
        self.at = self.io_at = self.wake_at = self.gpu_at = None
        self.io_prev, self.wake_prev, self.gpu_prev, self.gpu_files = 0, {}, 0, None


class Processes:
    def __init__(self, fs, hz=HZ):
        self.fs, self.hz = fs, hz
        self.table = {}
        self.at = None
        self.restless = False  # something wakes up very often
        self.tight = 1.0       # 0: plenty of free memory, so holding some harms nobody. 1: it is scarce

    # one pass over everything ------------------------------------------------
    def sweep(self, now, detail=0.0):
        """Refresh all processes. Those above `detail` % CPU also get I/O and wakeups."""
        root, table = self.fs.root, self.table
        dt = (now - self.at) if self.at is not None else 0.0
        seen = set()
        self.restless = False
        for d in os.listdir(root + "/proc"):
            if not d.isdigit():
                continue
            pid = int(d)
            seen.add(pid)
            p = table.get(pid)
            if p is None:
                try:
                    p = Proc(pid, os.open(f"{root}/proc/{d}/stat", os.O_RDONLY | os.O_CLOEXEC))
                except OSError:
                    continue
                table[pid] = p
            try:
                raw = os.pread(p.fd, 1024, 0)
            except OSError:
                raw = b""
            if not raw:  # it ended; its number may already belong to another
                self._drop(pid)
                continue
            if raw == p.raw:
                p.cpu = p.faults = p.io = p.wake = p.gpu = 0.0
            else:
                self._update(p, raw, now)
                if p.at is not None and not p.kernel and p.cpu > detail:
                    self._details(p, now)
                    self.restless = self.restless or p.wake > 250
                elif p.cpu <= detail:
                    p.io = p.wake = 0.0
            p.at = now
            if dt and not p.kernel:
                p.blocked = p.blocked * 0.5 + (0.5 if p.state == "D" else 0.0)
        for pid in [x for x in table if x not in seen]:
            self._drop(pid)
        self.at = now

    def _drop(self, pid):
        p = self.table.pop(pid, None)
        if p:
            os.close(p.fd)

    def _update(self, p, raw, now):
        comm, state, ppid, maj, ticks, threads, start, rss = parse_stat(raw.decode("utf-8", "replace"))
        dt = (now - p.at) if p.at is not None else 0.0
        if p.raw is None or comm != p.comm:
            p.kernel = pid_is_kernel(p.pid, ppid)
            if p.kernel:
                p.unit, p.name = "kernel", comm
            else:
                p.cgroup = (self.fs.read(f"/proc/{p.pid}/cgroup") or "").strip().rpartition("::")[2]
                p.unit = unit_of(p.cgroup)
                p.name = display_name(comm, self.fs.read(f"/proc/{p.pid}/cmdline"))
        p.cpu = max(0.0, 100 * (ticks - p.ticks) / self.hz / dt) if dt > 0 else 0.0
        p.faults = max(0.0, (maj - p.majflt) / dt) if dt > 0 else 0.0
        p.raw, p.comm, p.state, p.ppid, p.majflt = raw, comm, state, ppid, maj
        p.ticks, p.threads, p.start = ticks, threads, start
        if rss != p.pages:
            # Its own memory only: pages shared by 80 Android processes must not count 80 times.
            f = (self.fs.read(f"/proc/{p.pid}/statm") or "").split()
            p.pages, p.rss = rss, max(0, int(f[1]) - int(f[2]) if len(f) > 2 else rss) * PAGE

    def _details(self, p, now):
        base = f"/proc/{p.pid}"
        total = 0
        for line in (self.fs.read(base + "/io") or "").splitlines():
            if line.startswith(("read_bytes", "write_bytes")):
                total += int(line.split()[1])
        if p.io_at is not None and now > p.io_at:
            p.io = max(0.0, (total - p.io_prev) / 1048576 / (now - p.io_at))
        p.io_prev, p.io_at = total, now
        # How often its threads were put on a core: each is a wakeup or a preemption.
        runs = {}
        try:
            tids = os.listdir(self.fs.root + base + "/task")
        except OSError:
            tids = []
        for t in tids:
            f = (self.fs.read(f"{base}/task/{t}/schedstat") or "").split()
            if len(f) == 3:
                runs[t] = int(f[2])
        if p.wake_at is not None and now > p.wake_at:
            p.wake = sum(max(0, n - p.wake_prev.get(t, 0)) for t, n in runs.items()) / (now - p.wake_at)
        p.wake_prev, p.wake_at = runs, now

    def ticks_now(self, p):
        """Processor time up to this moment, without waiting for the next sweep."""
        try:
            return parse_stat(os.pread(p.fd, 1024, 0).decode("utf-8", "replace"))[4]
        except (OSError, ValueError, IndexError):
            return p.ticks

    def gpu_fds(self, p):
        out = []
        base = f"{self.fs.root}/proc/{p.pid}/fd"
        try:
            for fd in os.listdir(base):
                if os.readlink(f"{base}/{fd}").startswith("/dev/dri/"):
                    out.append(fd)
        except OSError:
            pass
        return out

    def sample_gpu(self, now):
        """Time each process kept the GPU busy, from the DRM driver's own books."""
        seen = set()
        for p in self.table.values():
            if p.kernel or p.rss < 20 << 20:
                continue
            if p.gpu_files is None or (p.gpu_at and now - p.gpu_at > 60):
                p.gpu_files = self.gpu_fds(p)
            busy = 0
            for fd in p.gpu_files:
                text = self.fs.read(f"/proc/{p.pid}/fdinfo/{fd}") or ""
                client = re.search(r"drm-client-id:\s*(\d+)", text)
                ns = re.search(r"drm-engine-gpu:\s*(\d+)", text)
                if client and ns and client[1] not in seen:
                    seen.add(client[1])
                    busy += int(ns[1])
            if p.gpu_at is not None and now > p.gpu_at and busy >= p.gpu_prev:
                p.gpu = min(100.0, (busy - p.gpu_prev) / 1e7 / (now - p.gpu_at))
            p.gpu_prev, p.gpu_at = busy, now

    # views ---------------------------------------------------------------------
    def score(self, p):
        return impact(p.cpu, p.io, p.wake, p.gpu, 0 if p.kernel else self.tight * p.rss / (1 << 30), p.blocked, p.faults)

    def root_of(self, p):
        """The oldest ancestor in the same unit that is not just a launcher."""
        seen = set()
        while True:
            up = self.table.get(p.ppid)
            if up is None or up.pid in seen or up.unit != p.unit or up.comm in LAUNCHERS or up.name in LAUNCHERS:
                return p
            seen.add(p.pid)
            p = up

    def key_of(self, p):
        """(key, name) of the group a process belongs to."""
        if p.kernel:
            return "kernel", "kernel"
        if p.unit == "waydroid.slice":
            return "waydroid", "waydroid"
        if p.unit.startswith(("wayland-wm@", "session-", "app-")) or not p.unit.endswith(".service"):
            name = self.root_of(p).name
            return f"{p.unit}:{name}", name
        return p.unit, p.unit.removesuffix(".service")

    def asleep(self, cgroup):
        """Frozen by the kernel's freezer: it cannot run at all until it is thawed."""
        return len(cgroup) > 1 and "frozen 1" in (self.fs.read(f"/sys/fs/cgroup{cgroup}/cgroup.events") or "")

    def android_memory(self):
        """Android's apps share pages with each other, so only the container knows the true sum."""
        text = self.fs.read("/sys/fs/cgroup/lxc.payload.waydroid/memory.stat") or ""
        return sum(int(x) for x in re.findall(r"^(?:anon|shmem) (\d+)$", text, re.M)) or None

    def groups(self, drain_ma=None):
        """Processes rolled up by unit, and by program where many share one unit."""
        out = {}
        for p in self.table.values():
            key, name = self.key_of(p)
            g = out.get(key)
            if g is None:
                g = out[key] = {"key": key, "name": name, "unit": p.unit, "pids": 0, "pid": p.pid, "start": p.start, "top": -1.0,
                                "cpu": 0.0, "rss": 0, "io": 0.0, "wake": 0.0, "gpu": 0.0, "blocked": 0.0, "faults": 0.0, "critical": False,
                                "asleep": False, "oldest": p.start, "cgroup": p.cgroup}
            g["pids"] += 1
            g["oldest"] = min(g["oldest"], p.start)
            if p.kernel and not p.cpu:
                g["critical"] = True
                continue
            own = self.score(p)
            if own > g["top"]:
                g["top"], g["pid"], g["start"] = own, p.pid, p.start
            for k in ("cpu", "io", "wake", "gpu", "faults", "rss"):
                g[k] += getattr(p, k)
            g["blocked"] = max(g["blocked"], p.blocked)
            g["critical"] = g["critical"] or is_critical(p)
        load = sum(g["cpu"] + 1.5 * g["gpu"] for g in out.values())
        for g in out.values():
            if g["key"] == "waydroid":
                g["rss"] = self.android_memory() or g["rss"]
                g["cgroup"] = "/lxc.payload.waydroid"  # its helpers outside the container are never frozen
            # Only what stands still and is big enough to matter is worth the question.
            g["asleep"] = not g["critical"] and g["cpu"] < 1 and g["rss"] > 50 << 20 and self.asleep(g["cgroup"])
            g["oldest"] = round(g["oldest"] / self.hz)
            g["impact"] = impact(g["cpu"], g["io"], g["wake"], g["gpu"], 0 if g["key"] == "kernel" else self.tight * g["rss"] / (1 << 30), g["blocked"], g["faults"])
            # An estimate: the drain above the ideal, shared out by CPU and GPU time.
            g["ma"] = round(drain_ma * (g["cpu"] + 1.5 * g["gpu"]) / load) if drain_ma and load > 0 else None
            if g["ma"]:
                g["impact"] = round(min(100.0, g["impact"] + min(30, g["ma"] / 15)), 1)
            g["level"] = level(g["impact"])
            g["rss"] = round(g["rss"] / (1 << 20))
            g["blocked"] = round(g["blocked"], 2)
            for k in ("cpu", "io", "gpu", "faults"):
                g[k] = round(g[k], 1)
            g["wake"] = round(g["wake"])
            g["service"] = g["cgroup"].startswith("/system.slice/")
            del g["top"], g["cgroup"]
        return sorted(out.values(), key=lambda g: (-g["impact"], -g["rss"], g["key"]))

    def stall(self, pid):
        """How long the process's own cgroup waited, in % of the last 10 s."""
        p = self.table.get(pid)
        if p is None or len(p.cgroup) < 2:
            return None
        worst = None
        for name, kind in (("cpu", "some"), ("memory", "full"), ("io", "some")):
            m = re.search(kind + r" avg10=([\d.]+)", self.fs.read(f"/sys/fs/cgroup{p.cgroup}/{name}.pressure") or "")
            if m:
                worst = max(worst or 0.0, float(m[1]))
        return worst

    def listing(self, sort="impact", query="", limit=500):
        rows = []
        q = query.lower()
        for p in self.table.values():
            if q and q not in p.name.lower() and q not in p.unit.lower() and q != str(p.pid):
                continue
            s = self.score(p)
            rows.append({"pid": p.pid, "ppid": p.ppid, "name": p.name, "unit": p.unit, "state": p.state, "start": p.start,
                         "cpu": round(p.cpu, 1), "rss": round(p.rss / (1 << 20)), "io": round(p.io, 2), "wake": round(p.wake),
                         "gpu": round(p.gpu, 1), "impact": s, "level": level(s), "critical": is_critical(p), "key": self.key_of(p)[0]})
        key = sort if sort in ("impact", "cpu", "rss", "io", "wake", "gpu") else "impact"
        if sort in ("pid", "name"):
            rows.sort(key=lambda r: r[sort])
        else:
            rows.sort(key=lambda r: (-r[key], -r["rss"], r["pid"]))
        return rows[:limit]

    def detail(self, pid):
        """What a report needs about one process. PSS is slow to add up, so only here."""
        p = self.table.get(pid)
        if not p:
            return None
        pss = re.search(r"^Pss:\s+(\d+)", self.fs.read(f"/proc/{pid}/smaps_rollup") or "", re.M)
        cmd = (self.fs.read(f"/proc/{pid}/cmdline") or "").replace("\0", " ").strip()
        wchan = (self.fs.read(f"/proc/{pid}/wchan") or "").strip()
        return {"pid": pid, "ppid": p.ppid, "name": p.name, "unit": p.unit, "state": p.state, "threads": p.threads,
                "cmdline": cmd[:400] or f"[{p.comm}]", "cpu": round(p.cpu, 1), "gpu": round(p.gpu, 1),
                "rss_mb": round(p.rss / (1 << 20)), "pss_mb": int(pss[1]) // 1024 if pss else None,
                "io_mb_s": round(p.io, 2), "wake_s": round(p.wake), "wchan": wchan if wchan not in ("", "0") else "-",
                "impact": self.score(p), "level": level(self.score(p))}


def pid_is_kernel(pid, ppid):
    return pid == 2 or ppid == 2


def is_critical(p):
    if p.unit == "waydroid.slice":  # Android's own init and friends: the phone runs without them
        return False
    return p.kernel or p.pid == 1 or p.comm in CRITICAL or p.name in CRITICAL or p.unit.startswith("nexus-asteroids-")
