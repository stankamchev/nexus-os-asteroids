# A made-up phone: just enough /proc and /sys, with the odd answers the real one gives.
import pathlib
import sys

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent), str(pathlib.Path(__file__).resolve().parent.parent.parent / "nexus-check"), "/usr/lib/nexus-check"]
from perfguard import redact  # noqa: E402
from perfguard.fs import Fs  # noqa: E402

ENODATA = object()


class Phone:
    def __init__(self, root):
        self.root = root
        self.fs = Fs(str(root))
        self.broken = set()
        real = self.fs.read
        self.fs.read = lambda p, size=65536: None if p in self.broken else real(p, size)

    def put(self, path, text):
        p = self.root / path.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        if text is ENODATA:
            self.broken.add(path)
            text = ""
        if p.is_symlink():
            p.unlink()
        p.write_text(str(text))

    def psi(self, cpu=0.0, mem=0.0, io=0.0, totals=(0, 0, 0)):
        for name, some, full, t in (("cpu", cpu, 0.0, totals[0]), ("memory", mem, mem, totals[1]), ("io", io, io, totals[2])):
            self.put(f"/proc/pressure/{name}", "".join(f"{k} avg10={v:.2f} avg60={v:.2f} avg300={v:.2f} total={t}\n" for k, v in (("some", some), ("full", full))))

    def battery(self, status="Discharging", ua=-250000, uv=3850000, cap=80, counter=3736000, **more):
        b = "/sys/class/power_supply/qcom-battmgr-bat/"
        for k, v in {"type": "Battery", "status": status, "capacity": cap, "voltage_now": uv, "current_now": ua, "charge_counter": counter,
                     "charge_now": ENODATA, "charge_full": ENODATA, "charge_full_design": ENODATA, "temp": 280, "power_now": 126074459, **more}.items():
            self.put(b + k, v)

    def soc(self, gpu=264, temp=36.0, load=(0, 1000), screen="On", avail=7.0, frames=0, refresh=0, touch=0):
        busy, idle = load
        self.put("/proc/stat", f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\n" + "".join(f"cpu{i} {busy} 0 0 {idle} 0 0 0 0 0 0\n" for i in range(8)) + "intr 1\n")
        for p, cpus, top in ((0, "0 1 2 3", 1804800), (4, "4 5 6", 2400000), (7, "7", 2496000)):
            d = f"/sys/devices/system/cpu/cpufreq/policy{p}/"
            self.put(d + "related_cpus", cpus), self.put(d + "scaling_cur_freq", 787200), self.put(d + "cpuinfo_max_freq", top)
        self.put("/sys/class/devfreq/3d00000.gpu/cur_freq", gpu * 1000000), self.put("/sys/class/devfreq/3d00000.gpu/max_freq", 1050000000)
        self.put("/sys/class/devfreq/1d84000.ufshc/cur_freq", 75000000)
        for i, (n, t) in enumerate((("cpuss0-thermal", temp), ("gpuss0-thermal", temp - 2), ("ddr-thermal", 35), ("nsphvx0-thermal", 35), ("modem0-thermal", 35))):
            self.put(f"/sys/class/thermal/thermal_zone{i}/type", n), self.put(f"/sys/class/thermal/thermal_zone{i}/temp", int(t * 1000))
        self.put("/proc/meminfo", f"MemTotal:       11744051 kB\nMemFree: 1 kB\nMemAvailable:   {int(avail * 1048576)} kB\nSwapTotal: 4194304 kB\nSwapFree: 4194304 kB\n")
        self.put("/proc/vmstat", "pgpgin 0\npgpgout 0\npgmajfault 0\n")
        self.put("/sys/class/drm/card0-DSI-1/dpms", screen)
        self.put("/sys/kernel/debug/dri/ae01000.display-controller/crtc-0/status", f"crtc:67\n\nvblank fps:{refresh} count:{refresh} total:1000ms total_framecount:{frames}\n")
        self.put("/proc/interrupts", "           CPU0       CPU1\n 181:     100       0  msmgpio          19 Edge      spi0.0\n 184: 5 6 GICv3 1 Level msm\n")
        self.put("/sys/kernel/irq/181/per_cpu_count", f"{touch},0")

    def proc(self, pid, comm, ppid=1, ticks=0, cgroup="/system.slice/x.service", cmd=None, state="S", rss=5000, rbytes=0, wbytes=0, runs=None, start=500, maj=0):
        d = f"/proc/{pid}/"
        self.put(d + "stat", f"{pid} ({comm}) {state} {ppid} 1 1 0 -1 0 10 0 {maj} 0 {ticks} 0 0 0 20 0 3 0 {start} 1000000 {rss} 0 0\n")
        self.put(d + "cgroup", f"0::{cgroup}\n")
        self.put(d + "cmdline", "\0".join(cmd if cmd is not None else ["/usr/bin/" + comm]) + "\0")
        self.put(d + "io", f"rchar: 1\nwchar: 1\nread_bytes: {rbytes}\nwrite_bytes: {wbytes}\ncancelled_write_bytes: 0\n")
        self.put(d + "wchan", "do_epoll_wait")
        for t, n in (runs or {pid: 0}).items():
            self.put(f"{d}task/{t}/schedstat", f"1 2 {n}\n")

    def sleep_state(self, island=0, apss=0, irqs=None, wakeups=None):
        for name, ticks in (("adsp_island", island), ("apss", apss)):
            self.put("/sys/kernel/debug/qcom_stats/" + name, f"Count: 3\nLast Entered At: 1\nLast Exited At: 2\nAccumulated Duration: {ticks}\n")
        self.put("/proc/interrupts", "           CPU0       CPU1\n" + "".join(f" {i + 10}: {n} 0 GICv3 1 Level {k}\n" for i, (k, n) in enumerate((irqs or {}).items())))
        self.put("/sys/kernel/debug/wakeup_sources", "name\t\tactive_count\tevent_count\twakeup_count\texpire_count\tactive_since\ttotal_time\tmax_time\tlast_change\tprevent_suspend_time\n"
                 + "".join(f"{k}\t\t{n}\t\t{n}\t\t0\t\t0\t\t0\t\t{n * 3}\t\t1\t\t99\t\t0\n" for k, n in (wakeups or {}).items()))


def redactor(phone):
    phone.put("/etc/passwd", "root:x:0:0::/root:/bin/bash\nalice:x:1000:1000:Alice Example:/home/alice:/bin/bash\n")
    phone.put("/etc/hostname", "alices-phone\n")
    phone.put("/sys/devices/soc0/serial_number", "3344556677\n")
    phone.put("/proc/cmdline", "quiet androidboot.serialno=ZX9000FOO1 ro\n")
    phone.put("/etc/NetworkManager/system-connections/CafeWifi.nmconnection", "[connection]\nid=CafeWifi\n[wifi]\nssid=67;97;102;101;50;\n")
    return redact.Redactor({**redact.identifiers(phone.fs), **redact.modem("modem.3gpp.operator-name : Telco-X\nmodem.generic.own-numbers.value[1] : 359881112223\n")})
