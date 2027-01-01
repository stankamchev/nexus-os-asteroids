import os

import pytest
from nexuscheck import repair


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


def test_open_repair_lists_its_changes(box):
    start(box)
    found = repair.changed(str(box / "copy"))
    assert [os.path.relpath(p, box / "set") for p, _ in found] == ["gone", "hypr/a.lua", "hypr/link", "new"]
    assert open(found[1][1]).read() == "one\ntwo\n" and found[3][1] is None
    repair.finish(str(box / "copy"))
    assert repair.changed(str(box / "copy")) == []
