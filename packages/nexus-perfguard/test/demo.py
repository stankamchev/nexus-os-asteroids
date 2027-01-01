#!/usr/bin/env python3
"""The real daemon watching a made-up phone in trouble: for the screens, and for looking at them.
usage: demo.py SOCKET [calm]"""
import asyncio
import math
import os
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from phone import Phone, redactor  # noqa: E402
from perfguard import unused  # noqa: E402
from perfguard.daemon import Daemon  # noqa: E402

unused.ASLEEP_S = 20

NAMES = ["pipewire", "wireplumber", "ModemManager", "NetworkManager", "hexagonrpcd", "polkitd", "upowerd", "bluetoothd", "imsd", "nfc-open",
         "systemd-journald", "systemd-logind", "dbus-broker", "wpa_supplicant", "tqftpserv", "sshd", "fwupd", "udisksd", "colord", "feedbackd"]
WM = "/user.slice/user-1000.slice/user@1000.service/session.slice/wayland-wm@nexus.service"


def paint(p, t, calm):
    k = 0 if calm else 1
    wave = 0 if calm else max(0, math.sin(t / 5)) ** 3
    p.psi(cpu=k * (14 + 24 * wave) + .3, io=k * 9 + .1, totals=(int(t * 184000 * k), 0, int(t * 90000 * k)))
    p.battery(ua=-684000 if k else -231000, uv=3800000, cap=88)
    p.soc(gpu=1050 if k else 264, temp=46 + 14 * wave if k else 36, load=(int(t * 620 * k), int(t * 380 + 5000)), avail=3.6 if k else 7, frames=int(t * 78 * k), refresh=120 * k)
    p.proc(2, "kthreadd", ppid=0, cgroup="/")
    p.proc(100, "Hyprland", ppid=50, cgroup=WM, ticks=int(t * 4), rss=45000)
    p.proc(110, "quickshell", ppid=100, cgroup=WM, ticks=int(t * 3), rss=42000)
    p.proc(120, "brave", ppid=100, cgroup=WM, ticks=int(t * 22 * k), rss=150000, runs={120: int(t * 120 * k)})
    p.proc(4182, "waydroid-netd", ppid=300, cgroup="/lxc.payload.waydroid", ticks=int(t * 96 * k), rss=200000, runs={4182: int(t * 849 * k)}, wbytes=int(t * 3.2 * k * 1048576))
    p.proc(500, "localsend", ppid=100, cgroup="/user.slice/user-1000.slice/user@1000.service/app.slice/app-localsend.scope", rss=290000)
    p.put("/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/app-localsend.scope/cgroup.events", "populated 1\nfrozen 1\n")
    for i, n in enumerate(NAMES):
        p.proc(300 + i, n, cgroup=f"/system.slice/{n}.service", rss=1500 + 900 * (i % 7))


async def main(path, calm):
    with tempfile.TemporaryDirectory() as tmp:
        phone = Phone(pathlib.Path(tmp) / "root")
        (phone.root / "proc").mkdir(parents=True)
        t0 = time.monotonic() - 40
        paint(phone, 0, calm)
        redactor(phone)
        phone.put("/proc/cmdline", "androidboot.slot_suffix=_b")
        for i, n in enumerate(("modemst1", "modemst2", "fsg", "fsc")):
            phone.put(f"/sys/class/block/sda{i}/uevent", f"PARTNAME={n}\n"), phone.put(f"/sys/class/block/sda{i}/ro", 1)
        d = Daemon(phone.fs, tmp)

        async def output(*cmd):
            return "".join(f"[{i}.0] waydroid-netd: retry {i} on CafeWifi from 192.168.1.9\n" for i in range(30)) if cmd[0] == "journalctl" else ""
        d.output = output

        async def nobody(t):
            pass
        d.find_session = nobody
        for s in range(0, 40):
            paint(phone, s, calm)
            d.now and d.detector.step(t0 + s, d.now)
            d.measure(t0 + s)
        d.battery.history.clear()
        d.battery.history.extend((t0 - 60 * (400 - i), 90 + 200 * (i > 300) + (500 * abs(math.sin(i / 9)) if i > 330 else 0), 88) for i in range(400))
        for name, mah in (("+screen", 410), ("brave", 265), ("waydroid", 190), ("+system", 96), ("+sleep", 61), ("claude", 33), ("foot", 8), ("+dark", 4), ("localsend", 2)):
            d.usage.add(name, mah, 2100)
        if not calm:
            for p in range(-14, 0):  # somebody scrolled through it
                x = d.ring.points[p]
                d.ring.points[p] = (*x[:5], [118, 116, 90, 41, 22, 35, 64, None, None, 30, 52, 88, 110, 117][p])
            d.smooth.last = {"app": "brave", "fps": 54, "lost": 38, "time": 0}
            d.rough.append({"app": "brave", "key": "brave", "fps": 54, "lost": 38, "holes": 9, "seconds": 11, "longest_ms": 240, "cause": "cpu",
                            "why": "the processor has too much to do", "busiest": "brave"})
            inc = d.stutters(t0 + 40)[0]
            inc["after"] = {"who": "FAULT_GUARD", "case": 12, "ago": 150, "text": "It began 2 minutes after the repair of FAULT_GUARD case 12. Undo that repair?"}
            await d.file(inc, None, tell=False)

            def undoable(r):  # the stand-in for the undo command in test/all leaves this file
                return {**r, "after": {**r["after"], "undone": os.path.exists(path + ".undone")}} if r.get("after") else r
            d.undoable = undoable

        async def world():
            while True:
                paint(phone, time.monotonic() - t0, calm)
                await asyncio.sleep(.5)
        task = asyncio.create_task(world())
        await d.run(path)
        task.cancel()

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], "calm" in sys.argv))
