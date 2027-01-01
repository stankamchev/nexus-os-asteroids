import asyncio
import json
import os

import pytest
import records as r
from faultguard import cli, dispatch, repair
from test_daemon import d, go  # noqa: F401


@pytest.fixture
def box(tmp_path):
    (tmp_path / "set/hypr").mkdir(parents=True)
    (tmp_path / "set/hypr/a.lua").write_text("one\ntwo\n")
    (tmp_path / "set/hypr/b.lua").write_text("b\n")
    (tmp_path / "set/gone").write_text("gone\n")
    os.symlink("a.lua", tmp_path / "set/hypr/link")
    return tmp_path


def start(box):
    repair.keep(str(box / "copy"), [str(box / "set")])
    (box / "set/hypr/a.lua").write_text("one\nTWO\n")
    (box / "set/new").write_text("new\n")
    (box / "set/gone").unlink()
    (box / "set/hypr/link").unlink()
    os.symlink("b.lua", box / "set/hypr/link")


def test_only_changes_are_kept_and_undone(box):
    start(box)
    m = repair.finish(str(box / "copy"))
    assert [os.path.relpath(f["path"], box / "set") for f in m["files"]] == ["gone", "hypr/a.lua", "hypr/link", "new"]
    assert "-two" in m["files"][1]["diff"] and "+TWO" in m["files"][1]["diff"]
    assert not (box / "copy/before" / str(box / "set/hypr/b.lua")[1:]).exists()
    os.chmod(box / "set/hypr/b.lua", 0o600)  # somebody else's work
    assert all(why == "" for _, why in repair.undo(str(box / "copy")))
    assert (box / "set/hypr/a.lua").read_text() == "one\ntwo\n" and (box / "set/gone").read_text() == "gone\n"
    assert not (box / "set/new").exists() and os.readlink(box / "set/hypr/link") == "a.lua"
    assert repair.undo(str(box / "copy")) == []  # once is enough


def test_later_work_is_not_overwritten(box):
    start(box)
    repair.finish(str(box / "copy"))
    (box / "set/hypr/a.lua").write_text("the owner's own later change\n")
    out = dict(repair.undo(str(box / "copy")))
    assert "changed again" in out[str(box / "set/hypr/a.lua")] and (box / "set/hypr/a.lua").read_text().startswith("the owner")


def test_undo_in_the_middle(box):
    start(box)
    repair.undo(str(box / "copy"))
    assert (box / "set/hypr/a.lua").read_text() == "one\ntwo\n"


def test_keep_more_later(box):
    repair.keep(str(box / "copy"), [str(box / "set/hypr")])
    repair.keep(str(box / "copy"), [str(box / "set/gone"), str(box / "set/notyet")])
    (box / "set/notyet").write_text("x")
    repair.undo(str(box / "copy"))
    assert not (box / "set/notyet").exists()


def test_private_files_show_no_lines(box):
    os.chmod(box / "set/hypr/a.lua", 0o600)
    start(box)
    assert repair.finish(str(box / "copy"))["files"][1]["diff"] == []


def test_administrator_part(box, monkeypatch, capfd):
    monkeypatch.setattr(os, "umask", lambda m: 0)
    real, asked = repair.subprocess.call, []
    monkeypatch.setattr(repair.subprocess, "call", lambda c, **k: asked.append(c) or 0 if c[0] == "systemctl" else real(c, **k))
    have = {"a": "1-1", "b": "1-1", "c": "1-1"}
    monkeypatch.setattr(repair, "ROOT", str(box / "root"))
    monkeypatch.setattr(repair, "SYSTEM", [str(box / "set")])
    monkeypatch.setattr(repair, "packages", lambda: dict(have))
    assert repair.as_root(["run", "3", f"echo x > {box}/set/hypr/b.lua; exit 4"]) == 4
    assert repair.as_root(["run", "3", "true"]) == 0
    assert len(repair.steps(3, str(box / "root"))) == 1  # a step without changes leaves nothing
    assert repair.as_root(["run", "3", "echo ran", "/tmp/anything"]) == 126 and "ran\n" not in capfd.readouterr().out
    assert repair.as_root(["run", "3", f"echo y > {box}/set/hypr/b.lua"]) == 0 and len(repair.steps(3)) == 2  # within the same second
    assert repair.as_root(["undo", "3"]) == 0 and (box / "set/hypr/b.lua").read_text() == "b\n"


def test_packages_go_back(tmp_path):
    (tmp_path / "a-1-1-any.pkg.tar.xz").touch(), (tmp_path / "a-1-1-any.pkg.tar.xz.sig").touch()
    assert repair.old_package("a", "1-1", [str(tmp_path)]).endswith("a-1-1-any.pkg.tar.xz")
    assert repair.old_package("a", "1", [str(tmp_path)]) is None
    calls = []
    here = {"new": "1-1", "z": "3-1"}
    bad = repair.put_back_packages([["new", None, "1-1"], ["z", "1-1", "2-1"], ["lost", "1-1", None]], lambda c: calls.append(c) or 0, lambda: here)
    assert calls == [["pacman", "-R", "--noconfirm", "new"]]
    assert "changed again" in bad[0][1] and "no longer on the phone" in bad[1][1]


def test_where_root_may_write():
    assert repair.trusted("/etc/hostname") and repair.trusted("/usr/lib/new-file")
    for p in ("/tmp/x", "/home", "/proc/sys/x", "/boot/x", "/", "etc", "/etc/../tmp/x", "/no/such/folder/x"):
        assert not (repair.trusted(p) and p != "/home"), p


@pytest.mark.parametrize("cmd", ["pacman -Syu", "pacman --noconfirm -Sy foo", "pacman -Su", "nexus-update", "yay -Syu", "systemctl reboot", "fastboot flash boot x",
                                 "dd if=a of=/dev/sda", "rm -r /var/lib/faultguard", "rmtfs -P"])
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


def test_text_for_the_agent():
    t = dispatch.fix_text(7)
    assert "{" not in t and "faultguard run 7" in t and "wait for my yes" in t


def test_fix_offline_starts_nothing(monkeypatch, capsys):
    monkeypatch.setattr(cli, "rpc", lambda *a, **k: {"case": 1, "prompt": "x", "status": "OPEN"})
    monkeypatch.setattr(dispatch, "online", lambda: False)
    with pytest.raises(SystemExit) as e:
        cli.fix(type("A", (), {"case": 1, "json": True, "new": True}))
    assert e.value.code == 3 and json.loads(capsys.readouterr().out)["event"] == "offline" and asyncio
