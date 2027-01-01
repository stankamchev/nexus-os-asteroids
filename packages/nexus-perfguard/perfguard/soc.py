# SPDX-License-Identifier: MIT
"""Chip, graphics, memory, storage and screen readings."""
import re

ZONES = {  # block on the chip drawing -> thermal zone names
    "cpu": r"cpu", "gpu": r"gpuss", "ram": r"ddr", "npu": r"nsp", "modem": r"modem\d",
    "video": r"video", "camera": r"camera", "skin": r"(pm7550|pmr735b|skin)",
}
CORE_ZONES = r"(cpuss0|gpuss0|ddr)-thermal"  # enough while nobody is looking


class Soc:
    def __init__(self, fs):
        self.fs = fs
        self.at = None
        self.prev = {}
        self.ema = None
        self.policies = []
        for p in fs.glob("/sys/devices/system/cpu/cpufreq/policy*"):
            cpus = [int(c) for c in (fs.read(p + "/related_cpus") or "0").split()]
            self.policies.append((p + "/scaling_cur_freq", cpus, fs.num(p + "/cpuinfo_max_freq") or 0))
        self.gpu = next(iter(fs.glob("/sys/class/devfreq/*gpu*")), None)
        self.ufs = next(iter(fs.glob("/sys/class/devfreq/*ufs*")), None)
        self.zones = []
        for z in fs.glob("/sys/class/thermal/thermal_zone*"):
            name = (fs.read(z + "/type") or "").strip()
            block = next((b for b, rx in ZONES.items() if re.match(rx, name)), None)
            if block:
                self.zones.append((z + "/temp", name, block, bool(re.match(CORE_ZONES, name))))
        self.dpms = next(iter(fs.glob("/sys/class/drm/card*-DSI-*/dpms")), None)
        self.crtc = next(iter(fs.glob("/sys/kernel/debug/dri/*display-controller/crtc-0/status")), None)
        self.touch = self._touch_irq()
        self.decoder = next(iter(fs.glob("/sys/bus/platform/devices/*.video-codec/power/runtime_status")), None)
        self.speakers = []

    def _touch_irq(self):
        for line in (self.fs.read("/proc/interrupts") or "").splitlines():
            if re.search(r"\b(spi0\.0|goodix\S*|fts\S*|\S*touch\S*)\s*$", line):
                return "/sys/kernel/irq/%s/per_cpu_count" % line.split(":")[0].strip()
        return None

    def _playing(self):
        """Sound is coming out, or the video chip is at work."""
        if self.decoder and (self.fs.read(self.decoder) or "").strip() == "active":
            return True
        self.speakers = self.speakers or self.fs.glob("/proc/asound/card*/pcm*p/sub*/status")  # the sound card may come after us
        return any("RUNNING" in (self.fs.read(p) or "") for p in self.speakers)

    def _rate(self, key, value, dt):
        old = self.prev.get(key)
        self.prev[key] = value
        return max(0.0, (value - old) / dt) if old is not None and dt > 0 and value is not None else 0.0

    def sample(self, now, full=True):
        fs, dt = self.fs, (now - self.at) if self.at is not None else 0
        out = {}
        # cores
        loads = []
        for line in (fs.hot("/proc/stat") or "").splitlines():
            if not line.startswith("cpu"):
                break
            name, *v = line.split()
            v = [int(x) for x in v]
            idle, total = v[3] + v[4], sum(v[:8])
            oi, ot = self.prev.get(name, (idle, total))
            self.prev[name] = (idle, total)
            loads.append(round(100 * (1 - (idle - oi) / (total - ot)), 1) if total > ot else 0.0)
        out["cpu"] = {
            "load": loads[0] if loads else 0.0, "cores": loads[1:],
            "clusters": [{"cpus": c, "mhz": (fs.num(p, True) or 0) // 1000, "max": m // 1000} for p, c, m in self.policies],
        }
        # graphics
        hz = fs.num(self.gpu + "/cur_freq", True) if self.gpu else None
        cap = fs.num(self.gpu + "/max_freq", True) if self.gpu else None
        out["gpu"] = {"mhz": (hz or 0) // 1000000, "max": (cap or 0) // 1000000}
        # heat
        temps, hottest = {}, None
        for path, name, block, core in self.zones:
            if not (full or core):
                continue
            t = fs.num(path, True)
            if t is None or not -30000 < t < 150000:
                continue
            t /= 1000
            temps[block] = max(t, temps.get(block, -99))
            if block in ("cpu", "gpu") and (hottest is None or t > hottest):
                hottest = t
        if hottest is not None:
            # A core can jump 20 degrees for a moment; what matters is staying hot.
            a = min(1.0, dt / 30) if self.ema is not None else 1.0
            self.ema = hottest if self.ema is None else self.ema + a * (hottest - self.ema)
        out["temp"] = {**{k: round(v, 1) for k, v in temps.items()}, "soc": round(self.ema, 1) if self.ema is not None else None}
        # memory and storage
        mem = {}
        for line in (fs.hot("/proc/meminfo") or "").splitlines():
            k, _, v = line.partition(":")
            if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                mem[k] = int(v.split()[0]) / 1048576
        total, avail = mem.get("MemTotal", 0), mem.get("MemAvailable", 0)
        vm = {}
        for line in (fs.hot("/proc/vmstat") or "").splitlines():
            k, _, v = line.partition(" ")
            if k in ("pgmajfault", "pgpgin", "pgpgout"):
                vm[k] = int(v)
        out["ram"] = {"used": round(total - avail, 2), "total": round(total, 1),
                      "swap": round(mem.get("SwapTotal", 0) - mem.get("SwapFree", 0), 2),
                      "majfault": round(self._rate("maj", vm.get("pgmajfault", 0), dt), 1)}
        out["io"] = {"read": round(self._rate("in", vm.get("pgpgin", 0), dt) / 1024, 2),
                     "write": round(self._rate("out", vm.get("pgpgout", 0), dt) / 1024, 2),
                     "mhz": (fs.num(self.ufs + "/cur_freq", True) or 0) // 1000000 if self.ufs else 0}
        # screen: frames really handed to the panel, next to the refreshes it asked for
        out["screen"] = (fs.hot(self.dpms) or "On").strip() == "On" if self.dpms else True
        m = re.search(r"fps:(\d+) count:(\d+) total:(\d+)ms total_framecount:(\d+)",
                      (fs.read(self.crtc) or "") if self.crtc and out["screen"] else "")
        frames = int(m[4]) if m else None
        out["fps"] = {"drawn": round(self._rate("frames", frames, dt), 1) if frames is not None else 0.0,
                      "refresh": int(m[1]) if m else 0}
        n = sum(int(x) for x in (fs.hot(self.touch) or "0").strip().split(",")) if self.touch else 0
        out["touch"] = round(self._rate("touch", n, dt), 1)
        out["playing"] = self._playing()
        self.at = now
        return out


def guard(fs):
    """The two promises this phone's owner made: boot slot B, and 4 modem partitions read-only."""
    slot = re.search(r"slot_suffix=_?(\w)", fs.read("/proc/cmdline") or "")
    found = locked = 0
    for p in fs.glob("/sys/class/block/sd*/uevent"):
        if re.search(r"(?m)^PARTNAME=(modemst1|modemst2|fsg|fsc)$", fs.read(p) or ""):
            found += 1
            locked += fs.num(p[:-6] + "ro") == 1
    return {"slot": slot[1].upper() if slot else None, "nv": found, "nv_ro": locked}
