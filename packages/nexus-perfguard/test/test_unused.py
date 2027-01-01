import subprocess
import time

import pytest

from perfguard import cli
from perfguard.procs import Processes
from perfguard.unused import Unused

APP = "/user.slice/user-1000.slice/user@1000.service/app.slice/app-localsend.scope"
LXC = "/lxc.payload.waydroid"


def run(phone, seconds, cpu=0, frozen=0, since=0, front=None, windows=(), step=30):
    """(hints, groups) after `seconds`, with an Android container and one app"""
    p, u, out = Processes(phone.fs, hz=100), Unused(), None
    phone.put(f"/sys/fs/cgroup{LXC}/memory.stat", f"anon {900 << 20}\nfile 99999999999\nshmem {100 << 20}\n")
    for t in range(0, seconds + 1, step):
        phone.put(f"/sys/fs/cgroup{LXC}/cgroup.events", f"populated 1\nfrozen {int(frozen and t >= since)}\n")
        phone.proc(40, "lxc-start", cgroup="/lxc.monitor.waydroid", rss=300, start=900)
        phone.proc(50, "init", cgroup=LXC, rss=400000, start=1000)
        phone.proc(51, "zygote", ppid=50, cgroup=LXC, rss=400000, start=1100)
        phone.proc(70, "localsend", cgroup=APP, ticks=t * cpu, rss=30000)
        phone.proc(80, "voxd", cgroup="/system.slice/voxd.service", ticks=t * cpu // 20)
        p.sweep(t)
        g = p.groups()
        u.step(t, g, front, None if windows is None else set(windows))
        out = u.list(g, 7210 + t)
    return out, {x["name"]: x for x in g}


def test_a_frozen_android_is_asleep_not_busy(phone):
    hints, g = run(phone, 330, frozen=1, since=30)
    assert g["waydroid"]["asleep"] and g["waydroid"]["rss"] == 1000  # the container's sum, not each app's
    assert [(h["key"], h["stop"]) for h in hints] == [("waydroid", True)]
    assert "no processor use, but it holds 1.0 GB. Started 2 h ago" in hints[0]["why"]
    assert run(phone, 300, frozen=1, since=30)[0] == [] and run(phone, 600)[0] == []
    assert len(run(phone, 0, frozen=1)[0]) == 1  # asleep before the watch began


def test_work_behind_the_scenes_is_pointed_out(phone):
    key = "app-localsend.scope:localsend"
    (h,), _ = run(phone, 1200, cpu=64)
    assert h["key"] == key and h["stop"] and "64% of a core" in h["why"] and "no window" in h["why"]
    assert "not in front" in run(phone, 1200, cpu=64, windows=[key])[0][0]["why"]
    assert run(phone, 1200, cpu=64, front=key)[0] == []       # the owner is using it
    assert run(phone, 1200, cpu=64, windows=None)[0] == []    # nobody can tell
    assert run(phone, 300, cpu=64)[0] == [] and run(phone, 1200, cpu=4)[0] == []


def test_it_is_fine_is_remembered(phone, tmp_path):
    import asyncio
    from perfguard.daemon import Daemon
    ask = lambda d, **p: asyncio.run(d.answer("set_fine", p))
    d = Daemon(phone.fs, str(tmp_path))
    assert ask(d, name="waydroid") == ["waydroid"]
    d = Daemon(phone.fs, str(tmp_path))  # after a restart
    hints, g = run(phone, 0, frozen=1)
    d.unused.step(0, list(g.values()))
    assert hints and d.unused.list(list(g.values()), 7210) == []
    assert ask(d, name="waydroid", fine=False) == [] and len(d.unused.list(list(g.values()), 7210)) == 1


def fake(monkeypatch, pid, start, critical=False, unit="app-x.scope"):
    g = {"key": f"{unit}:x", "name": "x", "unit": unit, "critical": critical, "rss": 10}
    rows = [{"pid": pid, "ppid": 1, "start": start, "key": g["key"]}]
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"groups": [g]} if m == "get_snapshot" else rows)


def test_android_is_not_mixed_up_with_its_launcher(monkeypatch, capsys):
    """Both are called waydroid: pressing STOP once did nothing because of that."""
    base = {"name": "waydroid", "critical": False, "rss": 1117}
    groups = [{**base, "key": "wayland-wm@nexus.service:waydroid", "unit": "wayland-wm@nexus.service"}, {**base, "key": "waydroid", "unit": "waydroid.slice"}]
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"groups": groups} if m == "get_snapshot" else [{"pid": 1 << 30, "ppid": 1, "start": 1, "key": "waydroid"}])
    ran = []
    monkeypatch.setattr(cli.subprocess, "run", lambda c, **k: ran.append(c))
    cli.stop(type("A", (), {"name": "waydroid"}))
    assert ran == [["waydroid", "session", "stop"]] and "waydroid is closed, 1.1 GB" in capsys.readouterr().out


def test_stop_closes_only_what_it_should(monkeypatch, capsys):
    child = subprocess.Popen(["sleep", "60"])
    try:
        start = int(open(f"/proc/{child.pid}/stat").read().rpartition(")")[2].split()[19])
        stop = lambda: cli.stop(type("A", (), {"name": "x"}))
        for bad in ({"critical": True}, {"unit": "voxd.service"}):
            fake(monkeypatch, child.pid, start, **bad)
            with pytest.raises(SystemExit, match="belongs to the system"):
                stop()
        fake(monkeypatch, child.pid, start + 1)  # the number belongs to another program by now
        stop()
        assert child.poll() is None
        fake(monkeypatch, child.pid, start)
        stop()
        time.sleep(0.1)
        assert child.poll() == -15 and "x is closed" in capsys.readouterr().out
    finally:
        child.kill()
        child.wait()
