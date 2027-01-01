import os
import time

import pytest
from nexuscheck import after, repair, trial
from test_repair import box  # noqa: F401
from test_trial import OLD, clock, now, root, write  # noqa: F401

NOW = time.time()


def made(folder, t, end, state="done", files=("x",), packages=()):
    os.makedirs(folder)
    repair.write(folder + "/repair.json", {"t": t, "end": end, "state": state, "roots": [], "was": {}, "packages": list(packages), "files": [{"path": p} for p in files]})


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(repair, "ROOT", str(tmp_path / "admin"))
    return str(tmp_path)


def own(home, guard, case):
    return repair.own(home, case, guard + "guard")


def test_only_what_begins_soon_after_a_repair(home):
    made(own(home, "perf", 12), NOW - 900, NOW - 600)
    ask = lambda t: after.before(t, home)
    assert ask(NOW - 1000) is None                                             # before it
    assert ask(NOW - 700) == {"who": "PERF_GUARD", "case": 12, "ago": 0}       # while it was made
    assert ask(NOW - 400)["ago"] == 200 and ask(NOW - 299) is None
    assert ask(NOW) is None and after.before(NOW, home, window=700)["case"] == 12


def test_the_last_one_counts_and_empty_or_undone_ones_do_not(home):
    made(own(home, "fault", 3), NOW - 200, NOW - 100)
    made(own(home, "perf", 4), NOW - 90, NOW - 50, state="undone")
    made(own(home, "perf", 5), NOW - 90, NOW - 50, files=())
    made(f"{home}/admin/case-003-{1}", NOW - 80, NOW - 70)
    made(f"{home}/admin/try-9", NOW - 20, NOW - 10)
    r = after.before(NOW, home)
    assert r == {"who": "FAULT_GUARD", "case": 3, "ago": 70} and after.undo(r) == "faultguard undo 3"
    made(own(home, "perf", 6), NOW - 60, NOW - 30)
    assert after.before(NOW, home)["case"] == 6
    assert not after.undone(r, home) and after.undone({"who": "PERF_GUARD", "case": 4}, home)


def test_both_guards_count_from_one(home):
    made(f"{home}/admin/perf-003-1", NOW - 80, NOW - 70, packages=[["mesa", "1", "2"]], files=())
    r = after.before(NOW, home)
    assert r["who"] == "PERF_GUARD" and after.undo(r) == "perfguard undo 3"
    assert repair.steps(3) == [] and repair.steps("p3") == [f"{home}/admin/perf-003-1"] and repair.tag(12) == repair.tag("12") == "case-012"
    for bad in ("x3", "3/../4", "", "pp3"):
        with pytest.raises(ValueError):
            repair.tag(bad)


def test_a_repair_that_is_still_open_counts_from_its_changes(home, tmp_path):
    f = tmp_path / "set/a.lua"
    f.parent.mkdir()
    f.write_text("x = 1\n")
    repair.keep(own(home, "perf", 7), [str(f.parent)])
    assert after.before(time.time(), home) is None  # nothing was changed yet
    f.write_text("x = 2\n")
    assert after.before(time.time() + 1, home)["case"] == 7
    f.unlink()
    assert after.before(time.time() + 1, home)["case"] == 7
    repair.undo(own(home, "perf", 7))
    assert after.before(time.time() + 1, home) is None


def test_words():
    say = lambda s: after.words({"who": "PERF_GUARD", "case": 12, "ago": s})
    assert say(20) == "It began just after the repair of PERF_GUARD case 12. Undo that repair?" and "3 minutes after" in say(185) and "began after the" in say(40000)


def test_a_broken_note_does_no_harm(home):
    os.makedirs(own(home, "perf", 1))
    with open(own(home, "perf", 1) + "/repair.json", "w") as f:
        f.write("{")
    assert after.before(NOW, home) is None


def test_administrator_steps_of_perfguard_can_be_undone(root):  # noqa: F811
    assert trial.as_root(["run", "p7", write(root)]) == 0 and trial.as_root(["run", "7", write(root, "x = 2")]) == 0
    assert len(repair.steps("p7")) == len(repair.steps(7)) == 1
    s = repair.summary(None, [repair.read(repair.steps("p7")[0])], "/home/x")
    assert s["state"] == "done" and s["admin"] and s["files"][0]["what"] == "changed"
    assert trial.as_root(["undo", "7"]) == 0 and now(root) == "x = 1\n"
    assert trial.as_root(["undo", "p7"]) == 0 and now(root) == OLD


def test_old_copies_go_but_never_one_on_trial(root):  # noqa: F811
    for n in range(45):
        made(f"{root}/root/perf-{n:03d}-{n}", NOW, NOW)
    made(f"{root}/root/case-001-1", NOW, NOW)
    assert trial.as_root(["run", "p50", write(root)]) == 0
    assert not os.path.exists(f"{root}/root/perf-004-4") and os.path.exists(f"{root}/root/perf-005-5")
    open(f"{root}/root/perf-005-5/pending", "w").close()
    trial.forget("perf-", 10)
    left = sorted(os.listdir(f"{root}/root"))
    assert "perf-005-5" in left and "perf-006-6" not in left and repair.steps("p50") and "perf-044-44" in left and "case-001-1" in left and len(left) == 12
