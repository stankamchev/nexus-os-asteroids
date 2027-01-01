import asyncio
import json
import os
import subprocess

import pytest
import records as r
from faultguard import cli, dispatch
from nexuscheck import repair
from test_daemon import d, go  # noqa: F401


@pytest.mark.parametrize("cmd", ["pacman -Syu", "pacman --noconfirm -Sy foo", "pacman -Su", "nexus-update", "yay -Syu", "systemctl reboot", "fastboot flash boot x",
                                 "dd if=a of=/dev/sda", "rm -r /var/lib/faultguard", "rmtfs -P", "sed -i s/a/b/ /usr/lib/nexus-check/nexuscheck/rules.py", "nexus-check as-root try x"])
def test_never(cmd):
    assert dispatch.forbidden(cmd)


@pytest.mark.parametrize("cmd", ["pacman -S --noconfirm foo", "pacman -U /var/cache/pacman/pkg/a.pkg.tar.xz", "systemctl restart bluetooth", "nexus-update add x.pkg.tar.xz"])
def test_allowed_to_ask(cmd):
    assert dispatch.forbidden(cmd) is None


def test_case_tells_the_repair(d, tmp_path, monkeypatch):  # noqa: F811
    home = tmp_path / "home/alice"
    (home / ".config/hypr").mkdir(parents=True)
    (home / ".config/hypr/x.lua").write_text("a = 1\n")
    d.home, d.undo_root = str(home), str(tmp_path / "none")
    go(d.entry(r.core()))
    d.cases.all[1]["last"] -= 100
    folder = repair.own(str(home), 1)
    repair.keep(folder, [str(home / ".config/hypr")])
    assert go(d.answer("repair_changed", {"case": 1, "running": True}))["state"] == "running" and d.snapshot()["repairing"] == 1
    (home / ".config/hypr/x.lua").write_text("a = 2\n")
    go(d.answer("close_case", {"case": 1, "note": "Changed a."}))
    rep = d.cases.all[1]["repair"]
    assert rep["state"] == "done" and rep["files"][0]["path"] == "~/.config/hypr/x.lua" and "+a = 2" in rep["files"][0]["diff"]
    assert "can be undone" in open(f"{d.cases.reports}/{d.cases.all[1]['report']}").read()
    assert not rep["admin"] and cli.describe(rep) == ""  # no password for the owner's own settings
    step = tmp_path / "none/case-001-5"
    os.makedirs(step)
    for state in ("done", "undone"):
        repair.write(str(step / "repair.json"), {"state": state, "packages": [["foo", "1-1", "2-1"]], "files": [{"path": "/etc/x", "was": None, "now": {}, "diff": []}]})
        rep = go(d.answer("repair_changed", {"case": 1}))
        assert rep["admin"] is (state == "done") and rep["state"] == "done"
        assert ("remove /etc/x" in cli.describe(rep)) is (state == "done")
    go(d.entry(r.core()))
    assert "did not hold" in d.cases.all[2]["why"]
    repair.undo(folder)
    assert go(d.answer("repair_changed", {"case": 1}))["state"] == "undone" and (home / ".config/hypr/x.lua").read_text() == "a = 1\n"


def test_nothing_changed_is_no_repair(d, tmp_path):  # noqa: F811
    d.home, d.undo_root = str(tmp_path / "h"), str(tmp_path / "none")
    go(d.entry(r.core()))
    repair.keep(repair.own(d.home, 1), [str(tmp_path / "h/x")])
    go(d.answer("repair_changed", {"case": 1, "running": True}))
    go(d.answer("close_case", {"case": 1, "force": True}))
    assert d.cases.all[1]["repair"] is None


def test_a_repair_that_breaks_a_rule_does_not_close(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(cli, "rpc", lambda m, **k: asked.append(m) or {"case": 3})
    monkeypatch.setattr(repair.phone, "look", lambda: {"always": {"sleep": None}, "before": {}, "failed": []})
    f = tmp_path / ".config/hypr/a.lua"
    f.parent.mkdir(parents=True)
    f.write_text("x = 1\n")
    repair.keep(cli.own_part(3), [str(f.parent)])
    f.write_text("x = {\n")
    a = type("A", (), {"case": 3, "note": "x"})
    with pytest.raises(SystemExit) as e:
        cli.done(a)
    assert "does not pass" in str(e.value) and not asked and "a.lua" in capsys.readouterr().out
    f.write_text("x = 2\n")
    cli.done(a)
    assert asked == ["close_case"]


@pytest.fixture
def window():
    p = subprocess.Popen(["sleep", "60"])
    yield p
    p.kill(), p.wait()


def test_one_repair_at_a_time(tmp_path, monkeypatch, capsys, window):
    from nexuscheck import slot
    from perfguard import cli as perf
    calls, ran, told = [], [], []
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "rpc", lambda m, **k: calls.append((m, k)) or {"case": k["case"], "status": "OPEN", "prompt": "x", "state": "done", "files": [1], "packages": [], "admin": True})
    for m in (cli, perf):
        monkeypatch.setattr(m, "hyprctl", lambda *a: "")
        monkeypatch.setattr(m, "own_screen", lambda: None)
        monkeypatch.setattr(m, "toast", told.append)
    monkeypatch.setattr(dispatch, "online", lambda: True)
    monkeypatch.setattr(repair, "remember", lambda f: None)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    code = [0]
    monkeypatch.setattr(dispatch.shared, "request", lambda c, *a: ran.append(c) or code[0])
    real = subprocess.Popen
    monkeypatch.setattr(perf.subprocess, "Popen", lambda a, **k: window if a[0] == "nexus-agent" else real(a, **k))
    A = lambda case, **k: type("A", (), {"case": case, "json": True, "new": True, "note": "", "command": "true", "keep": [], **k})

    def refused(f, a):
        with pytest.raises(SystemExit) as e:
            f(a)
        return e.value.code
    slot.take("PERF_GUARD", 7, "x"), slot.hand_over(window.pid)
    assert [refused(f, A(3)) for f in (cli.fix, cli.undo, cli.run)] == [75, 75, 75]
    assert not any(m == "repair_changed" for m, _ in calls) and not ran and not os.path.exists(cli.own_part(3))
    out = capsys.readouterr().out.splitlines()
    assert json.loads(out[0])["event"] == "busy" and "PERF_GUARD" in out[0] and "PERF_GUARD" in told[0] and "PERF_GUARD" in out[-1]

    slot.release("PERF_GUARD", 7)
    left = cli.own_part(2)  # an earlier agent was closed in the middle
    repair.keep(left, [str(tmp_path / "nothing")])
    monkeypatch.setattr(perf.subprocess, "run", lambda a, **k: calls.append(tuple(a)))
    cli.fix(A(3))
    assert ("faultguard", "sync", "2") in calls and repair.read(left)["state"] == "done"
    assert slot.holder()["pid"] == window.pid and ("repair_changed", {"case": 3, "running": True}) in calls
    assert refused(cli.run, A(3)) == 0 and ran == ["true"] and repair.read(cli.own_part(3))["commands"] == ["true"]
    code[0], calls[:] = 75, []
    assert refused(cli.run, A(3)) == 75 and repair.read(cli.own_part(3))["commands"] == ["true"] and calls[-1][1]["command"] is None  # it did not run
    f = tmp_path / ".config/hypr/a.lua"
    f.parent.mkdir(parents=True)
    f.write_text("x = 1\n")
    assert refused(cli.undo, A(3)) == 75 and f.exists() and "Nothing was undone" in told[-1] and repair.read(cli.own_part(3))["state"] != "undone"
    slot.take("FAULT_GUARD", 3, "x")
    monkeypatch.setattr(cli, "check", lambda a: 0)
    cli.done(A(3))
    assert slot.holder() is None


def test_administrator_commands_go_through_the_checks(monkeypatch):
    seen = {}
    monkeypatch.setattr(dispatch.shared, "approve", lambda *a, **k: seen.update(k) or 0)
    with pytest.raises(SystemExit):
        cli.approve(type("A", (), {"case": 3, "command": "echo a b", "result": "r", "keep": ["/opt/x"]}))
    assert seen["real"] == "/usr/bin/nexus-check as-root run 3 'echo a b' /opt/x"


def test_notes_join_the_question(tmp_path, monkeypatch):
    from perfguard.prompt import TASK
    (tmp_path / "n/x").mkdir(parents=True)
    (tmp_path / "n/x/SKILL.md").write_text("# X\n\n## Cameras\n\n- bind wl28681 again\n" + "- filler about nothing much\n" * 40)
    monkeypatch.setenv("NEXUS_NOTES", str(tmp_path / "n"))
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"title": "wireplumber failed", "name": "wireplumber", "unit": "", "frame": "", "text": [], "log": ["no cameras: wl28681"]})
    t = cli.with_notes(3, "facts\n\n" + TASK)
    assert "bind wl28681" in t and t.endswith(TASK) and "bind wl28681" in cli.with_notes(3, "facts only")


def test_text_for_the_agent():
    t = dispatch.fix_text(7)
    assert "{" not in t and "faultguard run 7" in t and "faultguard check 7" in t and "75" in t and "nexus-notes" in t and "wait for my yes" in t


def test_fix_offline_starts_nothing(monkeypatch, capsys):
    monkeypatch.setattr(cli, "rpc", lambda *a, **k: {"case": 1, "prompt": "x", "status": "OPEN"})
    monkeypatch.setattr(dispatch, "online", lambda: False)
    with pytest.raises(SystemExit) as e:
        cli.fix(type("A", (), {"case": 1, "json": True, "new": True}))
    assert e.value.code == 3 and json.loads(capsys.readouterr().out)["event"] == "offline" and asyncio
