import json
import multiprocessing
import os
import subprocess
import time

import pytest
from nexuscheck import repair, slot


@pytest.fixture(autouse=True)
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "set").mkdir()
    (tmp_path / "set/a").write_text("one\n")
    (tmp_path / "set/b").write_text("b\n")
    return tmp_path


def own(box, guard, case):
    return str(box / f".local/state/{guard}/repairs/case-{case:03d}")


@pytest.fixture
def window():
    p = subprocess.Popen(["sleep", "60"])
    yield p
    p.kill(), p.wait()


def close(p):
    p.kill(), p.wait()


def test_only_one_has_the_turn(run_dir, window):
    f = own(run_dir, "perfguard", 7)
    assert slot.take("PERF_GUARD", 7, f) is None
    slot.hand_over(window.pid)
    s = slot.take("FAULT_GUARD", 3, own(run_dir, "faultguard", 3))
    assert (s["who"], s["case"]) == ("PERF_GUARD", 7) and "PERF_GUARD" in slot.words(s) and "case 7" in slot.words(s)
    assert slot.take("PERF_GUARD", 7, f)["case"] == 7  # the same one again, too
    assert slot.other("PERF_GUARD", 7) is None and slot.other("PERF_GUARD", 8) and slot.other("FAULT_GUARD", 7)
    assert os.stat(slot.path()).st_mode & 0o077 == 0
    slot.release("FAULT_GUARD", 7)  # not theirs to give back
    assert slot.holder()
    slot.release("PERF_GUARD", 7)
    assert slot.holder() is None and slot.take("FAULT_GUARD", 3, "x") is None


def test_a_closed_window_gives_it_back(run_dir, window):
    slot.take("PERF_GUARD", 7, own(run_dir, "perfguard", 7))
    slot.hand_over(window.pid)
    close(window)
    assert slot.holder() is None and slot.take("FAULT_GUARD", 3, "x") is None


def test_another_program_with_the_same_number(run_dir, window):
    slot.take("PERF_GUARD", 7, "x")
    slot.hand_over(window.pid)
    with open(slot.path()) as f:
        s = json.load(f)
    with open(slot.path(), "w") as f:
        json.dump({**s, "born": s["born"] - 1}, f)
    assert slot.holder() is None


def test_a_finished_repair_gives_it_back_although_the_window_is_open(run_dir, window):
    f = own(run_dir, "faultguard", 3)
    slot.begin(f, [str(run_dir / "set")])
    repair.finish(f)
    slot.take("FAULT_GUARD", 3, f)  # a new attempt: the end of the old one does not count
    slot.hand_over(window.pid)
    assert slot.holder()
    slot.begin(f, [str(run_dir / "set")])
    assert slot.holder()
    repair.undo(f)  # the screen stopped answering: put back, and the same agent goes on
    assert slot.holder()
    repair.write(f + "/repair.json", {**repair.read(f), "state": "open"})
    repair.finish(f)  # the owner closed the case on the screen
    assert slot.holder() is None


def test_broken_file(run_dir):
    slot.take("PERF_GUARD", 7, "x")
    for text in ("", "{", "[]", "{}"):
        with open(slot.path(), "w") as f:
            f.write(text)
        assert slot.holder() is None
    assert slot.take("PERF_GUARD", 7, "x") is None


def grab(i, start, out):
    start.wait()
    out.put(i if slot.take("PERF_GUARD", i, "x") is None else None)
    while out.qsize() < 8:  # stay alive until everybody has asked
        time.sleep(0.005)


def test_a_race_has_one_winner(run_dir):
    m = multiprocessing.get_context("fork")
    for _ in range(5):
        start, out = m.Event(), m.Queue()
        ps = [m.Process(target=grab, args=(i, start, out)) for i in range(8)]
        [p.start() for p in ps]
        start.set()
        [p.join(20) for p in ps]
        assert len([x for x in (out.get(timeout=5) for _ in ps) if x is not None]) == 1


def test_left_behind_repairs_are_finished_and_can_be_undone(run_dir):
    a, f, mine = own(run_dir, "perfguard", 7), own(run_dir, "faultguard", 3), own(run_dir, "faultguard", 4)
    for x in (a, f, mine):
        slot.begin(x, [str(run_dir / "set")])
    (run_dir / "set/a").write_text("two\n")
    assert slot.wrap_up(mine) == [("FAULT_GUARD", 3), ("PERF_GUARD", 7)]
    assert repair.read(a)["state"] == "done" and repair.read(mine)["state"] == "open" and slot.wrap_up(mine) == []
    (run_dir / "set/b").write_text("later, not theirs\n")
    repair.undo(a)
    assert (run_dir / "set/a").read_text() == "one\n" and (run_dir / "set/b").read_text() == "later, not theirs\n"


def test_going_on_with_a_case_keeps_its_first_copies(run_dir):
    f, s = own(run_dir, "perfguard", 7), run_dir / "set"
    slot.begin(f, [str(s)])
    (s / "a").write_text("two\n"), (s / "b").unlink(), (s / "new").write_text("n\n"), (s / "x").write_text("x\n")
    repair.ran(f, "echo")
    repair.finish(f)
    (s / "x").write_text("somebody else\n")
    slot.begin(f, [str(s)])
    assert repair.read(f)["commands"] == ["echo"] and {os.path.basename(p) for p, _ in repair.changed(f)} == {"a", "b", "new"}
    (s / "a").write_text("three\n")
    assert all(not why for _, why in repair.undo(f))
    assert (s / "a").read_text() == "one\n" and (s / "b").read_text() == "b\n" and not (s / "new").exists() and (s / "x").read_text() == "somebody else\n"
    slot.begin(f, [str(s)])  # after an undo it starts from what is there now
    assert repair.changed(f) == []
