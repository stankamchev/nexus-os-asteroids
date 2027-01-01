import json

import pytest

from perfguard.procs import Processes
from perfguard.usage import SCREEN, SLEEP, SYSTEM, Usage

APP = "/user.slice/user-1000.slice/user@1000.service/app.slice/app-brave.scope"


def drive(phone, u, ma, cpu, steps=10, screen=True, floor=250, cable=()):
    p = Processes(phone.fs, hz=100)
    for i in range(steps + 1):
        t = i * 30
        phone.proc(10, "brave", cgroup=APP, ticks=i * 30 * cpu, start=100)
        phone.proc(11, "rmtfs", cgroup="/system.slice/rmtfs.service", ticks=i * 30 * 10, start=100)
        p.sweep(t)
        u.note({"discharging": i not in cable, "ma": ma})
        if i not in cable:
            u.step(t, 1000 + t, p.table, lambda x: (x.name, x.name == "rmtfs"), screen, floor)
    return u.view(1, 4670)


def test_the_sum_is_what_the_battery_lost(phone, tmp_path):
    u = Usage(str(tmp_path / "u.json"))
    v = drive(phone, u, ma=650, cpu=90)
    use = u.days[max(u.days)]["use"]
    assert sum(use.values()) == pytest.approx(650 * 300 / 3600) and v["seconds"] == 300
    # 90 % and 10 % of a core could take 310 mA: that much is theirs, the screen gets the rest.
    assert use["brave"] == pytest.approx(279 * 300 / 3600) and use[SYSTEM] == pytest.approx(31 * 300 / 3600)
    assert [r["name"] for r in v["rows"]] == ["Screen and the phone itself", "brave", "System programs"]


def test_apps_are_not_blamed_for_more_than_there_is(phone, tmp_path):
    u = Usage(str(tmp_path / "u.json"))
    drive(phone, u, ma=300, cpu=90)
    use = u.days[max(u.days)]["use"]
    assert use["brave"] + use[SYSTEM] == pytest.approx(50 * 300 / 3600) and use[SCREEN] == pytest.approx(250 * 300 / 3600)


def test_time_on_the_cable_does_not_count(phone, tmp_path):
    assert drive(phone, Usage(str(tmp_path / "u.json")), 650, 90, cable=range(11))["rows"] == []
    v = drive(phone, Usage(str(tmp_path / "u.json")), 650, 90, cable=(4, 5))
    assert v["seconds"] == 210  # 0-3 and 6-10


def test_sleep_and_restart(tmp_path):
    u = Usage(str(tmp_path / "u.json"))
    look = lambda charge, boot, off=True: {"charge": charge, "boot": boot, "discharging": off}
    u.slept(look(4000, 0), look(3935, 3600))
    u.slept(look(3935, 3600), look(3990, 7200, False))  # it was put on the cable
    u.slept(None, look(1, 1))
    for d in ("2020-01-01", "2020-01-02"):
        u.days[d] = {"s": 1.0, "use": {"old": 9.0}}
    u.save(0, now=True)
    again = Usage(str(tmp_path / "u.json"))
    assert again.view(7, 4670)["rows"] == [{"name": "Asleep", "app": False, "mah": 65.0, "pct": 1.4}]
    (tmp_path / "u.json").write_text('{"x": 3}')
    assert Usage(str(tmp_path / "u.json")).days == {}


def test_the_daemon_keeps_the_books(phone, tmp_path):
    import asyncio
    from test_daemon import daemon, fill
    d = daemon(phone, tmp_path)
    fill(d, phone, 95)
    v = asyncio.run(d.answer("get_usage", {}))
    assert v["rows"] and v["seconds"] == 90 and v["mah"] == round(684 * 90 / 3600)
    d.usage.save(0, now=True)
    assert json.load(open(tmp_path / "usage.json"))
