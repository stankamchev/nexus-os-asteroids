import json
import os
import subprocess
import time

import pytest
import records as r
from faultguard import cli, daemon as dm, dispatch, learn
from faultguard.cases import DAY
from nexuscheck import repair
from test_daemon import d, go  # noqa: F401


def mend(d, note="Corrected the name.", command=None, change=True):  # noqa: F811
    """One repair as the command line does it."""
    c = max(d.cases.open.values(), key=lambda c: c["case"])
    n, home = c["case"], d.home
    os.makedirs(home + "/.config/hypr", exist_ok=True)
    folder = repair.own(home, n)
    repair.keep(folder, [home + "/.config/hypr"])
    go(d.answer("repair_changed", {"case": n, "running": True}))
    if change:
        with open(home + "/.config/hypr/a.lua", "w") as f:
            f.write("good = 1\n")
    if command:
        repair.ran(folder, command)
        go(d.answer("repair_changed", {"case": n, "running": True, "command": command}))
    c["last"] -= 100
    go(d.answer("close_case", {"case": n, "note": note}))
    return c


@pytest.fixture
def e(d):  # noqa: F811
    os.makedirs(d.home + "/.config/hypr")
    with open(d.home + "/.config/hypr/a.lua", "w") as f:
        f.write("bad = 1\n")
    d.undo_root = d.home + "/none"
    return d


def test_remembered_and_offered_when_an_update_took_it_back(e):
    go(e.entry(r.core()))
    mend(e)
    assert len(learn.Rules(e.cases, e.home).rules) == 1  # also after a restart
    with open(e.home + "/.config/hypr/a.lua", "w") as f:
        f.write("bad = 1\n")
    go(e.entry(r.core()))
    c = e.cases.all[2]
    assert c["known"]["repeat"] and "the repair is known" in c["why"] and "LEARNED EARLIER" in c["prompt"]
    assert c["known"]["bad"] == 0 and "does not last" not in c["prompt"]  # the repair was fine, it was only taken back
    assert repair.again(repair.own(e.home, 1)) == [e.home + "/.config/hypr/a.lua"]
    assert open(e.home + "/.config/hypr/a.lua").read() == "good = 1\n"


def test_not_offered_while_it_is_still_in_place(e):
    go(e.entry(r.core()))
    mend(e)
    go(e.entry(r.core()))
    c = e.cases.all[2]
    assert not c["known"]["repeat"] and "did not hold" in c["why"] and "does not last" in c["prompt"]


def test_somebody_elses_version_is_left_alone(e):
    go(e.entry(r.core()))
    mend(e)
    with open(e.home + "/.config/hypr/a.lua", "w") as f:
        f.write("the owner's own\n")
    assert repair.again(repair.own(e.home, 1)) == []


def test_commands_are_offered_three_times_a_day(e):
    for i in range(4):
        go(e.entry(r.unit("bluetooth.service")))
        c = max(e.cases.open.values(), key=lambda c: c["case"])
        assert (c["known"] or {}).get("repeat", i == 0) is (i < 3), i
        e.state_of = lambda c: active()
        mend(e, "Started Bluetooth again.", "systemctl restart bluetooth", change=False)
    assert e.cases.all[1]["commands"] == ["systemctl restart bluetooth"]


async def active():
    return "active"


def test_an_administrator_repair_that_was_taken_back(e, tmp_path):
    etc, step = tmp_path / "etc.conf", e.home + "/none/case-001-1"
    etc.write_text("bad = 1\n")
    e.rules.undo_root = e.home + "/none"
    for i, back in ((1, "bad = 1\n"), (2, "good = 1\n")):
        go(e.entry(r.unit("bluetooth.service")))
        e.state_of = lambda c: active()
        if i == 1:
            repair.keep(step, [str(etc)])
            etc.write_text("good = 1\n")
            repair.finish(step)
            mend(e, "Corrected it.", "sed", change=False)
            etc.write_text(back)
        else:
            assert e.cases.all[2]["known"]["repeat"] and e.cases.all[2]["known"]["bad"] == 0


def test_undo_forgets(e):
    go(e.entry(r.core()))
    mend(e)
    repair.undo(repair.own(e.home, 1))
    go(e.answer("repair_changed", {"case": 1}))
    assert e.rules.rows() == []


def test_closed_by_the_owner_teaches_nothing(e):
    go(e.entry(r.core()))
    repair.keep(repair.own(e.home, 1), [e.home + "/.config/hypr"])
    go(e.answer("repair_changed", {"case": 1, "running": True}))
    go(e.answer("close_case", {"case": 1, "force": True, "note": "Closed by hand."}))
    assert not e.rules.rules


def test_lasting_and_similar(e):
    go(e.entry(r.core()))
    mend(e)
    go(e.settle(time.time() + DAY + 5))
    assert e.rules.rows()[0]["held"] and e.rules.rows()[0]["good"] == 1
    go(e.entry(r.core(trace=[("elsewhere", "demo")])))
    k = e.cases.all[2]["known"]
    assert not k["exact"] and not k["repeat"] and "A similar fault" in e.cases.all[2]["prompt"]


def test_private_things_are_not_in_the_rule(e):
    go(e.entry(r.core()))
    mend(e, "Changed /home/alice/x", "echo 192.168.1.9 > /etc/x")
    text = open(e.rules.file).read()
    assert "alice" not in text and "192.168" not in text and os.stat(e.rules.file).st_mode & 0o77 == 0


def test_looks_by_itself_only_when_switched_on(e):
    go(e.entry(r.core()))
    assert e.desk.started == []
    assert go(e.answer("set_auto", {"on": True})) is True and learn.Rules(e.cases, e.home).auto
    for i in range(7):
        go(e.entry(r.core(f"/usr/bin/p{i}")))
    assert [w for w, _ in e.desk.started] == ["look"] * learn.LOOKS
    assert "The AI is looking" in e.desk.texts[1][0]
    go(e.entry(r.core("/usr/bin/old", t=time.time() - 5000)))
    assert len(e.desk.started) == learn.LOOKS


def test_what_the_ai_found_is_told(e):
    go(e.entry(r.core()))
    e.desk.shown_as = lambda case: 5
    go(e.answer("looked", {"case": 1, "fix": False, "text": "It was stopped on purpose. " * 20}))
    assert e.desk.texts[-1][0].startswith("It was stopped") and len(e.desk.texts[-1][0]) < 240 and e.cases.all[1]["opinion"]["fix"] is False


def test_plain_answer():
    assert cli.plain("**Cause**: a typo.\n\n1. Fix it.\n\nFIX: yes") == ("Cause: a typo. Fix it.", True)
    assert cli.plain("Fine.\n**FIX: no**")[1] is False


def test_repeat_from_the_command_line(e, monkeypatch, capsys):
    go(e.entry(r.core()))
    mend(e)
    with open(e.home + "/.config/hypr/a.lua", "w") as f:
        f.write("bad = 1\n")
    go(e.entry(r.core()))
    e.cases.all[2]["last"] -= 100
    monkeypatch.setenv("HOME", e.home)
    monkeypatch.setattr(cli, "WAIT", 0)
    monkeypatch.setenv("XDG_RUNTIME_DIR", e.home)
    monkeypatch.setattr(cli, "rpc", lambda m, **p: go(e.answer(m, {k: v for k, v in p.items() if v is not None})))
    monkeypatch.setattr(cli, "hyprctl", lambda *a: "")
    monkeypatch.setattr(cli, "toast", print)

    class Line:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def sendall(self, b):
            self.q = json.loads(b)

        def makefile(self, *a, **k):
            return self

        def readline(self):
            return json.dumps({"result": go(e.answer(self.q["method"], self.q["params"]))})
    monkeypatch.setattr(cli, "line", Line)
    shown = []
    monkeypatch.setattr(cli, "ui", lambda a, offer=False: shown.append((a.case, offer)))
    cli.fix(type("A", (), {"case": 2, "new": False, "json": False}))
    assert shown == [(2, True)] and open(e.home + "/.config/hypr/a.lua").read() == "bad = 1\n"  # shown, not done
    from nexuscheck import slot
    other = subprocess.Popen(["sleep", "60"])
    slot.take("PERF_GUARD", 7, "x"), slot.hand_over(other.pid)
    with pytest.raises(SystemExit) as busy:
        cli.repeat(type("A", (), {"case": 2}))
    assert busy.value.code == 75 and open(e.home + "/.config/hypr/a.lua").read() == "bad = 1\n"
    other.kill(), other.wait()
    first = cli.own_part(1)  # the earlier repair also had a command, and the administrator's part is busy
    repair.write(first + "/repair.json", {**repair.read(first), "commands": ["true"]})
    monkeypatch.setattr(dispatch.shared, "request", lambda *a: 75)
    cli.repeat(type("A", (), {"case": 2}))
    assert "Something else is being changed" in capsys.readouterr().out and open(e.home + "/.config/hypr/a.lua").read() == "bad = 1\n"
    assert e.cases.all[2]["status"] == "OPEN" and slot.holder() is None and "commands" not in repair.read(cli.own_part(2))
    repair.write(first + "/repair.json", {**repair.read(first), "commands": []})
    cli.repeat(type("A", (), {"case": 2}))
    assert "It works again." in capsys.readouterr().out and open(e.home + "/.config/hypr/a.lua").read() == "good = 1\n"
    assert e.cases.all[2]["status"] == "DONE" and e.cases.all[2]["repair"]["state"] == "done"
    assert list(e.rules.rules.values())[0]["case"] == 2 and dm and dispatch
    with pytest.raises(SystemExit):
        cli.repeat(type("A", (), {"case": 1}))
