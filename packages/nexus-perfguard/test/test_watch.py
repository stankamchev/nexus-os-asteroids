import asyncio
import json
import os
import time

import pytest

from nexuscheck import repair
from perfguard import cli, detect, dispatch, prompt, report, session, watch
from perfguard.daemon import Daemon
from phone import redactor


def group(key="worker", cpu=0.0, service=True, unit=None, **k):
    return {"key": key, "name": key, "unit": unit or key + ".service", "pid": 7, "start": 1, "pids": 1, "cpu": cpu, "gpu": 0, "io": 0, "rss": 9, "wake": 0, "impact": 0, "level": "OK",
            "blocked": 0, "critical": False, "asleep": False, "ma": None, "service": service, **k}


def ctx(cpu=0.0, temp=34.0, profile="idle", discharging=True, **k):
    return {"profile": profile, "groups": [group(cpu=cpu, **k)], "battery": {"discharging": discharging}, "soc": {"temp": {"soc": temp}}}


def repaired(before=None, t=300):
    """A watch that knows ten minutes, then a repair until t + 100."""
    w = watch.Watch()
    for s in range(0, t, 5):
        w.note(s, before or ctx(3))
        w.turn(s, False)
    w.turn(t, True)
    w.note(t + 50, ctx(90, 60))  # the agent at work is not how the phone usually is
    w.turn(t + 100, False)
    return w


def follow(w, c, start=400, end=700, windows=()):
    found = []
    for t in range(start, end, 5):
        found += [(t, x) for x in w.step(t, c, windows)]
    return found


def test_busier_than_before():
    (t, x), = follow(repaired(), ctx(40))  # told once
    assert t == 460 and x[:5] == ("worker", "cpu", 3, 40, 28)
    i = detect.after_incident(x)
    assert i["rule"] == "after" and "works harder since a repair" in i["title"] and i["note"] == "3% of a core at most before it, now 40%."


def test_what_is_no_sign():
    assert follow(repaired(), ctx(27)) == []                                   # a little more
    assert follow(repaired(ctx(20)), ctx(40)) == []                            # it did that before too
    assert follow(watch.Watch(), ctx(90)) == []                                # no repair
    assert follow(repaired(), ctx(90), windows={"worker"}) == []               # the owner uses it
    assert follow(repaired(), ctx(90, service=False, profile="interactive")) == []  # the screen has work to do
    assert len(follow(repaired(), ctx(90, service=False))) == 1                # but not when nothing is going on
    assert len(follow(repaired(), ctx(90, profile="interactive"))) == 1        # a service has no reason either way
    assert follow(repaired(), ctx(90, unit="perfguardd.service")) == []
    w = repaired()
    for t in range(400, 700, 5):                                              # it comes and goes
        assert w.step(t, ctx(90 if t % 50 else 0)) == []


def test_hotter_than_before():
    (t, x), = follow(repaired(), ctx(3, 44))
    assert t == 580 and x[1:5] == ("temp", 34, 44, 42)  # a minute to cool down after the work, then two minutes
    assert detect.after_incident(x)["note"] == "34 °C at most before it, now 44 °C."
    assert follow(repaired(), ctx(3, 41.9)) == [] and follow(repaired(ctx(3, 38)), ctx(3, 45)) == []
    assert follow(repaired(), ctx(3, 44, discharging=False)) == []  # the charger warms it
    assert follow(repaired(), ctx(3, 44, profile="interactive")) == []
    w = repaired()
    follow(w, ctx(3, 44))
    assert w.still("heat", ctx(3, 43)) and not w.still("heat", ctx(3, 41)) and not w.still("worker", ctx(90))


def test_it_ends_after_five_minutes_and_starts_again():
    w = repaired()
    assert w.on
    w.turn(690, False)
    assert w.on
    w.turn(701, False)
    assert not w.on and follow(w, ctx(90), 705, 900) == []
    w.turn(710, True), w.turn(720, False)  # again at once: the first agent's work is not how the phone usually is
    assert len(follow(w, ctx(40), 720, 900)) == 1
    short = watch.Watch()
    short.note(0, ctx(3)), short.turn(5, True), short.turn(10, False)
    assert follow(short, ctx(90)) == []  # too little is known


def test_a_night_is_compared_with_the_nights_before():
    w = lambda ma, seconds=7200, **k: {"ma": ma, "error_ma": 5, "seconds": seconds, "discharging": True, **k}
    assert watch.worse(w(110), [w(60), w(64), w(62)]) == 62
    assert watch.worse(w(84), [w(60), w(64)]) is None and watch.worse(w(110), [w(60)]) is None
    assert watch.worse(w(110, 900), [w(60), w(64)]) is None and watch.worse(w(None), [w(60), w(64)]) is None
    assert watch.worse(w(110), [w(60), w(64), w(300, 400), w(None, discharging=False)]) == 62


class Session(session.Session):
    def __init__(self, home):
        super().__init__(os.getuid(), os.getgid(), str(home))
        self.run, self.said, self.did = str(home), [], []

    async def notify(self, case, title, text, urgent, replaces=0):
        self.said.append((case, title, text))

    async def hyprland(self, request):
        self.did.append(request)


@pytest.fixture
def guard(phone, tmp_path, monkeypatch):
    monkeypatch.setattr(repair, "ROOT", str(tmp_path / "admin"))
    redactor(phone)
    d = Daemon(phone.fs, str(tmp_path / "state"))
    (tmp_path / "state").mkdir()

    async def output(*cmd):
        return ""
    d.output = output
    d.session, d.open = Session(tmp_path), {}
    d.measure(0.0)
    return d


def change(home, case=12, end=None, who="perfguard"):
    f = repair.own(str(home), case, who)
    os.makedirs(f)
    end = end or time.time()
    repair.write(f + "/repair.json", {"t": end - 60, "end": end, "state": "done", "roots": [], "was": {}, "packages": [],
                                      "files": [{"path": f"{home}/a", "was": None, "now": {"mode": 420}, "diff": []}]})


def test_a_warning_soon_after_a_repair_offers_to_undo_it(guard, tmp_path):
    change(tmp_path)
    inc = detect.incident("PERF_SLOWDOWN", "cpu", "Apps are waiting for the processor", 20, 12, "%", 15, group())
    r = asyncio.run(guard.file(dict(inc)))
    case, title, text = guard.session.said[0]
    assert title == inc["title"] and text.endswith("limit 12. It began just after the repair of PERF_GUARD case 12. Undo that repair?")
    guard.session.shown[5] = case

    async def tap(which):
        guard.session._signal("ActionInvoked", (5, which))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    asyncio.run(tap("undo"))
    assert guard.session.did == ["dispatch hl.dsp.exec_cmd('perfguard undo 12')"]
    asyncio.run(tap("default"))
    assert "perfguard ui --case" in guard.session.did[1]
    x = asyncio.run(guard.answer("get_report", {"case": case}))
    assert x["after"]["case"] == 12 and x["after"]["undone"] is False and "just after the repair" in report.markdown(x) and "may be chance" in prompt.build(x)
    os.remove(f"{tmp_path}/a") if os.path.exists(f"{tmp_path}/a") else None
    m = repair.read(repair.own(str(tmp_path), 12, "perfguard"))
    repair.write(repair.own(str(tmp_path), 12, "perfguard") + "/repair.json", {**m, "state": "undone"})
    assert asyncio.run(guard.answer("get_report", {"case": case}))["after"]["undone"] is True
    asyncio.run(guard.answer("close_case", {"case": case, "force": True}))
    assert guard.session.undo == {}


def test_without_a_repair_nothing_is_different(guard, tmp_path):
    change(tmp_path, end=time.time() - 4000)
    inc = detect.incident("PERF_SLOWDOWN", "cpu", "Apps are waiting", 20, 12, "%", 15, group())
    r = asyncio.run(guard.file(dict(inc)))
    assert guard.session.said[0][2].endswith("limit 12") and guard.session.undo == {} and json.load(open(r["path"]))["after"] is None
    late = detect.after_incident(("worker", "cpu", 3, 40, 28, 60, group()))
    guard.watch.hot["worker"] = ("cpu", 28)
    assert asyncio.run(guard.file(late)) is None and len(guard.session.said) == 1 and guard.watch.hot == {}


def test_the_watch_runs_inside_the_service(guard, tmp_path, phone):
    """From the turn file to the notification, with the real loop's own steps."""
    def tick(t, ticks):
        phone.proc(900, "worker", cgroup="/system.slice/worker.service", ticks=ticks)
        phone.soc(temp=34, load=(0, t * 800)), phone.psi(), phone.battery(ua=-200000, uv=3800000)
        return guard.measure(float(t))
    turn, ticks = tmp_path / "nexus-repair.json", 0
    for t in range(5, 200, 5):
        assert tick(t, ticks) == []
        if t % 30 == 0:
            guard.look_for_repair(t)
    from nexuscheck import slot
    turn.write_text(json.dumps({"who": "PERF_GUARD", "case": 12, "folder": "/none", "t": time.time(), "pid": os.getpid(), "born": slot.born(os.getpid())}))
    guard.look_for_repair(200)
    assert guard.watch.was and not guard.watch.on
    turn.unlink()
    change(tmp_path)
    guard.look_for_repair(230)
    assert guard.watch.on
    found = []
    for t in range(235, 400, 5):
        ticks += 300  # 60% of a core
        found += tick(t, ticks)
    assert [i["rule"] for i in found] == ["after"] and found[0]["culprit"]["name"] == "worker"
    r = asyncio.run(guard.file(found[0]))
    assert "works harder since a repair" in guard.session.said[0][1]
    with pytest.raises(ValueError, match="still there"):
        asyncio.run(guard.answer("close_case", {"case": r["case"]}))
    asyncio.run(guard.settle(400.0))
    assert guard.open[r["case"]][3] is None  # still so
    for t in range(400, 480, 5):
        tick(t, ticks)
    asyncio.run(guard.settle(480.0))
    asyncio.run(guard.settle(480.0 + 1800))
    assert guard.open == {} and guard.watch.hot == {}


def test_the_loop_looks_for_repairs(guard):
    async def go():
        seen = asyncio.Event()
        guard.look_for_repair = lambda t: seen.set()
        task = asyncio.create_task(guard.loop())
        await asyncio.wait_for(seen.wait(), 5)
        task.cancel()

    async def nobody(t):
        pass
    guard.find_session, guard.measure = nobody, lambda t: []
    asyncio.run(go())


def test_first_long_sleep_after_a_repair(guard, tmp_path):
    now = time.time()
    night = lambda ago, ma: {"start": now - ago, "end": now - ago + 7200, "seconds": 7200, "ma": ma, "error_ma": 2, "pct_hr": 2.0, "discharging": True, "wakeups": [], "irqs": [["wlan (1)", 9]], "residency": {}}
    with open(tmp_path / "state/sleeps.jsonl", "w") as f:
        f.write("".join(json.dumps(night(a, 62)) + "\n" for a in (90000, 60000)))
    change(tmp_path, 5, end=now - 40000)
    asyncio.run(guard.woke(night(8000, 92)))  # below the usual limit of 100
    (case, title, text), = guard.session.said
    assert title == "Sleep uses more battery since a repair" and text == "Usually about 62 mA while asleep, this time 92 mA. It began after the repair of PERF_GUARD case 5. Undo that repair?"
    assert guard.session.undo[case] == "perfguard undo 5"
    asyncio.run(guard.woke(night(100, 92)))  # the second one is no longer new
    assert len(guard.session.said) == 1


def test_undo_takes_back_both_parts(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    f = tmp_path / "set/a"
    f.parent.mkdir()
    f.write_text("old\n")
    repair.keep(cli.own_part(7), [str(f.parent)])
    f.write_text("new\n")
    asked, told, code = [], [], [0]
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"admin": True, "files": [], "packages": []})
    monkeypatch.setattr(cli, "toast", told.append), monkeypatch.setattr(cli, "own_screen", lambda: None), monkeypatch.setattr(cli, "hyprctl", lambda *a: "")
    monkeypatch.setattr(dispatch, "request", lambda c, by, refuse: asked.append(by) or code[0])
    a = type("A", (), {"case": 7})
    for code[0] in (125, 75):  # refused, or somebody else is at work: then nothing is undone by half
        with pytest.raises(SystemExit):
            cli.undo(a)
        assert f.read_text() == "new\n"
    code[0] = 0
    cli.undo(a)
    assert f.read_text() == "old\n" and asked[-1] == ("perfguard", "approve", "--undo", "7") and told[-1] == "The repair of case 7 is undone."


def test_the_undo_window_runs_only_the_undo(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"files": [{"path": "/etc/a", "what": "new", "admin": True, "undone": False}], "packages": [["mesa", "1", "2"]]})
    monkeypatch.setattr(dispatch, "approve", lambda c, r, **k: seen.update(k, command=c) or 0)
    A = lambda **k: type("A", (), {"result": "r", "command": "", "case": None, "undo": None, **k})
    for a, real in ((A(undo=7), "as-root undo p7"), (A(case=7, command="true"), "as-root run p7 true"), (A(command="true"), "as-root try true")):
        with pytest.raises(SystemExit):
            cli.approve(a)
        assert seen["real"].endswith(real), seen["real"]
    with pytest.raises(SystemExit):
        cli.approve(A(undo=7))
    assert seen["command"] == "remove /etc/a\npackage mesa: back to 1"
