import asyncio
import json
import os
import stat

import pytest

from perfguard import dbus, detect, suspend
from perfguard.daemon import Daemon
from test_collectors import busy_phone, snap
from phone import redactor


def daemon(phone, tmp_path):
    redactor(phone)
    d = Daemon(phone.fs, str(tmp_path))

    async def output(*cmd):
        return "modem.3gpp.operator-name : Telco-X" if cmd[0] == "mmcli" else "[1.0] brave: /home/alice/x on CafeWifi 192.168.1.9\n" * 40 + "[2.0] kernel: audit: type=1327 proctitle=737368\n" * 9
    d.output = output
    return d


def fill(d, phone, seconds=40):
    found = []
    for t in range(seconds):
        busy_phone(phone, t * 100, t * 600, t << 20)
        phone.psi(cpu=18.4, totals=(t * 184000, 0, 0))
        phone.battery(ua=-684000, uv=3800000)
        phone.soc(temp=40, load=(t * 30, t * 70 + 1000))
        found += d.measure(float(t))
    return found


def test_from_stall_to_dossier_and_prompt(phone, tmp_path):
    d = daemon(phone, tmp_path)
    found = fill(d, phone)
    assert [i["rule"] for i in found] == ["cpu"] and found[0]["culprit"]["name"] == "brave"
    out = asyncio.run(d.file(found[0]))
    assert out["case"] == 1
    r = json.load(open(out["path"]))
    md = open(out["path"].replace(".json", ".md")).read()
    assert stat.S_IMODE(os.stat(out["path"]).st_mode) == 0o400
    assert len(r["processes"]) <= 5 and r["processes"][0]["name"] == "brave" and r["processes"][0]["wchan"] == "do_epoll_wait"
    assert len(r["seismograph"]) == 31 and r["seismograph"][-1]["psi"] == 18.4 and r["seismograph"][0]["t"] == -30 and len(r["logs"]) == 30
    for text in (json.dumps(r), md, r["prompt"]):
        for secret in ("proctitle", "alice", "CafeWifi", "192.168.1.9", "Telco-X"):
            assert secret not in text
    for must in ("aarch64", "Slot A", "ro=1", "rmtfs -P", "1050 MHz", "FD_MESA_DEBUG=gmem", "s2idle", "sleep_floor=true", "spm_lvl=5", "multi_windows=false",
                 "Lua", "brave", "18.4", "wakeups/s", "undone", "no commands", "FIX: yes, or FIX: no", "side effects", "684 mA"):
        assert must in r["prompt"], must
    assert asyncio.run(d.file(found[0]))["case"] == 2
    assert [x["case"] for x in d.store().index()] == [2, 1]


def test_bad_sleep_becomes_a_battery_dossier(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 3)
    phone.battery(counter=4000000)
    d.sleeps.sleep(snap(phone, d.battery, 0, 0, 0, wakeups={"qcom-battmgr": 1}))
    phone.battery(counter=3800000, cap=76)
    asyncio.run(d.woke(d.sleeps.wake(snap(phone, d.battery, 3600, 3600, 5, wakeups={"qcom-battmgr": 700}))))
    r = d.store().read(1)
    assert r["kind"] == "BATTERY_DRAIN" and r["value"] == 200.0 and r["standby"]["wakeups"][0][0] == "qcom-battmgr"
    assert "LAST SLEEP" in r["prompt"] and "qcom-battmgr x699" in r["prompt"]
    assert "SLEEP DRAIN" not in d.brief_line()  # the fake sleep ended in 1970
    assert len(asyncio.run(d.answer("get_battery_history", {}))["sleeps"]) == 1


def test_snapshot_shows_everything_and_finds_the_culprit(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 5)
    s = json.loads(json.dumps(d.snapshot()))
    assert s["culprit"]["name"] == "brave" and sum(g["pids"] for g in s["groups"]) + s["rest"]["pids"] == s["processes"]
    assert d.brief_line().startswith("PERF ")


def test_socket_end_to_end(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 3)

    async def go():
        path = str(tmp_path / "s.sock")
        server = await asyncio.start_unix_server(d.client, path)
        r, w = await asyncio.open_unix_connection(path)

        async def ask(line):
            w.write(line + b"\n")
            return json.loads(await asyncio.wait_for(r.readline(), 5))
        assert (await ask(b'{"id":1,"method":"get_brief_line"}'))["result"].startswith("PERF")
        assert "unknown" in (await ask(b'{"id":2,"method":"os.system"}'))["error"]
        assert "error" in await ask(b"rubbish") and "error" in await ask(b"[]") and "error" in await ask(b'{"method":"throttle_target"}')
        assert "never throttled" in (await ask(b'{"id":3,"method":"throttle_target","params":{"pid":100}}'))["error"]
        assert (await ask(b'{"id":4,"method":"generate_report"}'))["result"]["case"] == 1
        assert "NEVER DO" in (await ask(b'{"id":5,"method":"dispatch_ai_prompt"}'))["result"]["prompt"]
        assert (await ask(b'{"id":6,"method":"subscribe"}'))["result"] is True and len(d.subscribers) == 1
        w.close()
        server.close()
    asyncio.run(go())


def test_a_solved_case_leaves_the_list(phone, tmp_path):
    d = daemon(phone, tmp_path)
    inc = fill(d, phone)[0]
    ask = lambda m, **p: asyncio.run(d.answer(m, p))
    asyncio.run(d.file(inc))
    asyncio.run(d.file({**inc, "rule": "thermal"}))
    with pytest.raises(ValueError, match="still there: apps are waiting for the processor"):
        ask("close_case", case=1, note="fixed, trust me")  # the phone is still stuck
    assert [r["case"] for r in ask("list_reports")] == [2, 1]
    assert ask("close_case", case=2, note="cooled\x1b[2J down") == {"case": 2, "note": "cooled[2J down"}
    assert [r["case"] for r in ask("list_reports")] == [1] and ask("get_report")["case"] == 1
    for r in d.detector.rules:
        r.active = False
    ask("close_case", case=1, note="done")
    assert ask("list_reports") == [] and [r["done"]["note"] for r in ask("list_reports", closed=True)] == ["cooled[2J down", "done"]
    with pytest.raises(ValueError, match="no open case"):
        ask("get_report")
    assert asyncio.run(d.file(inc))["case"] == 3  # numbers are never reused


def test_what_is_over_closes_itself(phone, tmp_path):
    d = daemon(phone, tmp_path)
    inc = fill(d, phone)[0]

    async def go():
        shut = lambda: [r["case"] for r in d.store().index(closed=True) if r["done"]]
        t = 0.0
        await d.settle(t)
        await d.file(inc)
        await d.file({**inc, "rule": "manual"}, tell=False)  # asked for by hand
        await d.settle(5000.0)
        assert shut() == []  # still going on
        for r in d.detector.rules:
            r.active = False
        for case in (1, 3):
            if case == 3:
                await d.file(inc)
            await d.settle(t := t + 10000)
            await d.settle(t + 1790)
            assert case not in shut()
            await d.settle(t + 1800)
            assert case in shut()
        await d.file(inc)  # a third time in one day: that is a real problem
        await d.settle(t := t + 10000)
        await d.settle(t + 9000)
        assert shut() == [3, 1] and [r["case"] for r in d.store().index()] == [4, 2]
        d.open = None  # a restart finds the open ones again
        await d.settle(t)
        assert list(d.open) == [4]
    asyncio.run(go())


def test_the_owner_may_close_anything(phone, tmp_path):
    d = daemon(phone, tmp_path)
    asyncio.run(d.file(fill(d, phone)[0]))
    asyncio.run(d.answer("close_case", {"case": 1, "force": True}))
    assert asyncio.run(d.answer("list_reports", {})) == []


def test_old_cases_get_todays_question(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 3)
    path = asyncio.run(d.answer("generate_report", {}))["path"]
    r = json.load(open(path))
    os.chmod(path, 0o600)
    json.dump({**r, "prompt": "Put every command in a block"}, open(path, "w"))
    assert "with no commands" in asyncio.run(d.answer("dispatch_ai_prompt", {"case": 1}))["prompt"]


def test_dbus_round_trip():
    hints = {"urgency": ("y", 2), "name": ("s", "x")}
    m = dbus.message(7, 1, "susssasa{sv}i", ("A", 0, "i", "t\u00e9", "b", ["default", "Open"], hints, -1), path="/o", interface="i.f", member="Notify", destination="d.e")
    got = []
    b = dbus.Bus("", lambda *a: got.append(a))
    import struct
    size, _, head = struct.unpack_from("<III", m, 4)
    start = (16 + head + 7) // 8 * 8
    assert len(m) == start + size
    b._message(m[:1] + b"\x04" + m[2:], start, "<")
    assert got == [("Notify", ["A", 0, "i", "t\u00e9", "b", ["default", "Open"], {"urgency": 2, "name": "x"}, -1])]


def test_prepare_for_sleep_signals_drive_the_measurement(phone, tmp_path, monkeypatch):
    """A stand-in logind sends PrepareForSleep(true), then (false)."""
    d = daemon(phone, tmp_path)
    fill(d, phone, 3)
    times = iter([(0, 0, 0), (3600, 3600, 5)])
    real = suspend.snapshot

    def timed(fs, battery):
        w, bt, m = next(times)
        phone.battery(counter=4000000 if w == 0 else 3800000)
        return {**real(fs, battery), "wall": w, "boot": bt, "mono": m}
    monkeypatch.setattr(suspend, "snapshot", timed)
    done, freed = asyncio.Event(), []

    class FakeBus:
        def __init__(self, path, on_signal):
            self.emit = on_signal

        async def connect(self):
            return self

        async def match(self, rule):
            assert "PrepareForSleep" in rule

        async def call(self, *a):
            assert a[3] == "Inhibit" and a[5][3] == "delay"
            freed.append(os.open("/dev/null", os.O_RDONLY))
            if len(freed) == 1:
                self.emit("PrepareForSleep", [True])
                self.emit("PrepareForSleep", [False])
            else:
                done.set()

        def take_fd(self):
            return freed[-1]

        def close(self):
            pass
    monkeypatch.setattr("perfguard.daemon.Bus", FakeBus)

    async def go():
        task = asyncio.create_task(d.watch_sleep())
        await asyncio.wait_for(done.wait(), 5)
        task.cancel()
    asyncio.run(go())
    assert freed[1] == freed[0]  # the number was free again, so the sleep lock had been let go
    assert d.standby["ma"] == 200.0 and d.store().read(1)["rule"] == "standby"
    assert detect.standby_incident(d.standby)


def test_a_quiet_phone_is_looked_at_less_but_trouble_is_seen_at_once(phone, tmp_path):
    d = daemon(phone, tmp_path)
    looks, sweep = [], d.procs.sweep
    d.procs.sweep = lambda t, detail=0.0: (looks.append(t), sweep(t, detail))

    def tick(t, cpu=0.5):
        busy_phone(phone, round(t * 100) if cpu > 5 else 0, 0, 0)
        phone.psi(cpu=cpu)
        phone.soc(temp=34)
        return d.measure(t)
    for t in range(0, 121, 5):
        assert tick(float(t)) == [] and d.interval(t) == 5.0
    assert looks == [0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0, 105.0, 120.0]
    tick(125.0)
    assert d.stale
    asyncio.run(d.answer("get_processes", {}))  # whoever asks gets fresh figures
    assert len(looks) == 10 and not d.stale
    tick(130.0, cpu=18.0)  # in between two looks
    assert looks[-1] == 130.0 and d.interval(130.0) == 1.0
    found = [i for t in range(131, 146) for i in tick(float(t), cpu=18.0)]
    assert [(i["rule"], i["culprit"]["name"]) for i in found] == [("cpu", "brave")] and len(looks) == 26


def test_a_rule_that_waits_for_minutes_needs_no_closer_look(phone, tmp_path):
    """Right after the screen goes dark the drain is still that of a phone in use."""
    d, t, found = daemon(phone, tmp_path), 0.0, []
    phone.battery(ua=-600000)
    while t <= 320:
        phone.soc(temp=34, screen="Off")
        found += [(t, i["rule"]) for i in d.measure(t)]
        assert d.interval(t) == 5.0 or t >= 300
        t += d.interval(t)
    assert found == [(300.0, "score")]
