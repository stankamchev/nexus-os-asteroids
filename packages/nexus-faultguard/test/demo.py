#!/usr/bin/env python3
"""The real daemon with a made-up bad day: for the screens, and for looking at them.
usage: demo.py SOCKET [calm]"""
import asyncio
import json
import os
import pathlib
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), os.environ.get("PERFGUARD_SRC") or str(HERE.parent.parent / "nexus-perfguard"), "/usr/lib/nexus-perfguard",
                os.environ.get("NEXUSCHECK_SRC") or str(HERE.parent.parent / "nexus-check"), "/usr/lib/nexus-check"]
import records as r  # noqa: E402
from faultguard.cases import Cases  # noqa: E402
from faultguard.daemon import Daemon  # noqa: E402
from perfguard.fs import Fs  # noqa: E402


class Desk:
    uid = os.getuid()
    undo = {}

    def shown_as(self, case):
        return 0

    async def notify(self, *a):
        pass
    over = dismiss = notify

    async def start(self, what, case):
        pass

    async def config_errors(self):
        return []

    async def connect(self):
        return None


async def run(*cmd, **kw):
    if cmd[:2] == ("pacman", "-Qo"):
        return f"{cmd[2]} is owned by nexus-example 2.4.1-3\n"
    if cmd[0] == "journalctl":
        return "".join(f"2027-01-01T10:41:{i:02d}+0200 demo[4711]: opening stream {i}, buffer 0x{i * 4096:x}\n" for i in range(18))
    return ""


async def main(path, calm):
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "root"
        for p, text in {"proc/cmdline": "androidboot.slot_suffix=_b", "etc/passwd": "", "proc/modules": "ath11k_pci 40960 0 - Live 0x0\nath11k 720896 1 ath11k_pci, Live 0x0\nmsm 2490368 12 - Live 0x0\n",
                        "var/log/pacman.log": "[2026-12-31T20:10:00+0200] [ALPM] upgraded nexus-example (2.4.0-1 -> 2.4.1-3)\n"}.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_text(text)
        for i, n in enumerate(("modemst1", "modemst2", "fsg", "fsc")):
            d = root / f"sys/class/block/sda{i}"
            d.mkdir(parents=True)
            (d / "uevent").write_text(f"PARTNAME={n}\n"), (d / "ro").write_text("1")
        d = Daemon(Fs(str(root)), tmp)
        d.desk, d.cases, d.run_cmd = Desk(), Cases(tmp + "/incidents", tmp + "/reports"), run
        d.home = tmp + "/home"
        d.learning()
        d.changed = lambda event=None, real=d.changed: real(event) if d.subscribers else None
        now = time.time()
        if not calm:
            for i in range(7):
                await d.entry(r.android(t=now - 20000 + i))
            await d.entry(r.unit("archlinux-keyring-wkd-sync.service", t=now - 9000))
            await d.close(d.cases.all[2], "It went away by itself.")
            d.cases.all[1]["repair"] = {"state": "running", "files": [], "packages": [], "failed": []}
            d.cases.all[2]["repair"] = {"state": "done", "files": [{"path": "/etc/systemd/system/archlinux-keyring-wkd-sync.service.d/wait.conf", "what": "new", "admin": True, "undone": False, "diff": ["+[Unit]", "+After=network-online.target"]}],
                                        "packages": [["gnupg", "2.5.1-1", "2.5.2-1"]], "failed": []}
            c = d.cases.all[2]
            c.update(note="The key refresh started before the phone was online. It now waits for the network.", repair=None, commands=["systemctl edit archlinux-keyring-wkd-sync"])
            d.rules.learn(c, now - 90000)
            d.rules.settle(now)
            c["repair"] = {"state": "done", "files": [{"path": "/etc/systemd/system/archlinux-keyring-wkd-sync.service.d/wait.conf", "what": "new", "admin": True, "undone": False, "diff": ["+[Unit]", "+After=network-online.target"]}],
                           "packages": [["gnupg", "2.5.1-1", "2.5.2-1"]], "failed": [], "admin": True}
            await d.entry(r.unit("imsd.service", "timeout", t=now - 2400))
            await d.entry(r.kernel("remoteproc remoteproc1: crash detected in 3700000.remoteproc: type fatal error", t=now - 400))
            for i in range(3):
                await d.entry(r.kernel("qnoc-milos 1500000.interconnect: invalid resource", t=now))
            f = d.home + "/.local/state/perfguard/repairs/case-012"
            os.makedirs(f)
            with open(f + "/repair.json", "w") as x:
                json.dump({"t": now - 130, "end": now - 110, "state": "done", "files": [{"path": "/x"}], "packages": []}, x)
            for i in range(3):
                await d.entry(r.core("/usr/bin/wireplumber", t=now - 90 + i, user="wireplumber.service", trace=[("raise", "libc.so.6"), ("wp_node_activate", "libwireplumber-0.5.so.0"),
                              ("g_closure_invoke", "libgobject-2.0.so.0"), ("g_signal_emit", "libgobject-2.0.so.0"), ("pw_loop_iterate", "libpipewire-0.3.so.0"), ("main", "wireplumber")]))
        d.audited = now
        server, stop = await d.serve(path), asyncio.Event()
        await stop.wait()
        server.close()

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], "calm" in sys.argv))
