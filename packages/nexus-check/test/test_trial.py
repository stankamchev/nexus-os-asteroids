import fcntl
import os
import pathlib
import pty
import shutil
import signal
import subprocess
import sys
import time

import pytest
from nexuscheck import cli, health, phone, repair, rules, trial
from test_repair import box  # noqa: F401

FINE = {"always": {"sleep": None}, "before": {}, "failed": []}
BOTH = {"hyprland", "shell"}
PRETEND = str(pathlib.Path(__file__).with_name("pretend.py"))


class Clock:
    """A minute passes in no time. life(t) says what answers t seconds after the last start()."""

    def __init__(self, patch):
        self.t, self.zero, self.life, self.did = 1000.0, 1000.0, lambda t: BOTH, []
        patch.setattr(health, "now", lambda: self.t)
        patch.setattr(health, "sleep", self.sleep)
        patch.setattr(health, "alive", lambda: set(self.life(self.t - self.zero)))
        patch.setattr(health, "mend", lambda had: self.did.append("mend"))
        patch.setattr(health, "tell", lambda text, tries=10: self.did.append(text))

    def sleep(self, s):
        self.t += s
        self.tick()

    def tick(self):
        pass


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def root(box, monkeypatch, clock):  # noqa: F811
    real = subprocess.call
    monkeypatch.setattr(subprocess, "call", lambda c, **k: 0 if c[0] == "systemctl" else real(c, **k))
    monkeypatch.setattr(os, "umask", lambda m: 0)
    monkeypatch.setattr(repair, "ROOT", str(box / "root"))
    monkeypatch.setattr(repair, "SYSTEM", [str(box / "set")])
    monkeypatch.setattr(repair, "packages", lambda: {})
    monkeypatch.setattr(phone, "look", lambda: FINE)
    monkeypatch.setattr(trial, "LOCK", str(box / "lock"))
    monkeypatch.setattr(trial, "DB", str(box / "db.lck"))
    monkeypatch.setattr(trial, "arm", lambda folder: True)
    return box


def write(root, text="x = 1"):  # noqa: F811
    return f"echo '{text}' > {root}/set/hypr/a.lua"


def now(root):  # noqa: F811
    return (root / "set/hypr/a.lua").read_text()


OLD = "one\ntwo\n"


def cut_off(root, name="try-1", text="x = 1\n", finish=False):  # noqa: F811
    """What a crash leaves behind in the middle of a trial."""
    folder = f"{root}/root/{name}"
    repair.keep(folder, [str(root / "set")], {})
    trial.mark(folder)
    (root / "set/hypr/a.lua").write_text(text)
    if finish:
        repair.finish(folder, {})
    return folder


def test_administrator_part(root, capfd):
    assert trial.as_root(["run", "3", f"echo 'x = 1' > {root}/set/hypr/b.lua; exit 4"]) == 4
    assert trial.as_root(["run", "3", "true"]) == 0
    assert len(repair.steps(3)) == 1  # a step without changes leaves nothing
    assert trial.as_root(["run", "3", "echo ran", "/tmp/anything"]) == 126 and "ran\n" not in capfd.readouterr().out
    assert trial.as_root(["run", "3", f"echo 'x = 2' > {root}/set/hypr/b.lua"]) == 0 and len(repair.steps(3)) == 2  # within the same second
    assert trial.as_root(["undo", "3"]) == 0 and (root / "set/hypr/b.lua").read_text() == "b\n"


@pytest.mark.parametrize("what", [["run", "3"], ["try"]])
def test_a_bad_change_is_put_back_at_once(root, clock, capfd, what):
    assert trial.as_root([*what, f"echo 'x = {{' > {root}/set/hypr/a.lua; echo fine > {root}/set/new; rm {root}/set/gone"]) == repair.BAD
    assert now(root) == OLD and (root / "set/gone").exists() and not (root / "set/new").exists()
    out = capfd.readouterr().out
    assert "refused" in out and "a.lua" in out and "back as it was" in out
    assert os.listdir(root / "root") == [] and clock.did == []  # nothing left that could be undone twice


def test_a_good_change_stays(root, clock):
    assert trial.as_root(["run", "3", write(root)]) == 0 and len(repair.steps(3)) == 1
    assert not os.path.exists(repair.steps(3)[0] + "/pending") and clock.t - clock.zero < 10  # no longer than it takes
    assert trial.as_root(["try", write(root, "x = 2")]) == 0 and len(os.listdir(root / "root")) == 1
    assert now(root) == "x = 2\n"


def test_the_phone_has_a_say_too(root, monkeypatch):
    seen = iter([FINE, {**FINE, "always": {"sleep": "wrong"}}])
    monkeypatch.setattr(phone, "look", lambda: next(seen))
    assert trial.as_root(["try", write(root)]) == repair.BAD and now(root) == OLD


def test_trouble_from_before_does_not_block(root, monkeypatch):
    monkeypatch.setattr(phone, "look", lambda: {**FINE, "always": {"sleep": "wrong"}})
    assert trial.as_root(["try", "true"]) == 0


# The screen ------------------------------------------------------------------

@pytest.mark.parametrize("life", [set(), {"hyprland"}])
def test_a_dead_screen_takes_the_change_back(root, clock, capfd, life):
    clock.life = lambda t: life if now(root) != OLD else BOTH
    assert trial.as_root(["run", "3", write(root)]) == repair.BAD
    assert now(root) == OLD and not repair.steps(3) and 30 <= clock.t - clock.zero < 40
    assert "no longer answer" in capfd.readouterr().out and clock.did[0] == "mend" and "old settings are back" in clock.did[1]


def test_slow_is_not_dead(root, clock):
    clock.life = lambda t: BOTH if t == 0 or t > 20 else set()
    assert trial.as_root(["run", "3", write(root)]) == 0 and now(root) == "x = 1\n" and 20 < clock.t - clock.zero < 30


def test_coming_and_going_is_dead(root, clock):
    clock.life = lambda t: BOTH if t == 0 or t % 4 < 2 else set()
    assert trial.as_root(["run", "3", write(root)]) == repair.BAD and now(root) == OLD


@pytest.mark.parametrize("had", [set(), {"hyprland"}])
def test_not_blamed_for_what_was_broken_before(root, clock, had):
    clock.life = lambda t: had  # an empty one is also a phone where nobody is signed in
    assert trial.as_root(["run", "3", write(root)]) == 0 and now(root) == "x = 1\n" and clock.did == []


def test_nobody_waits_for_a_command_that_changed_nothing(root, clock):
    assert trial.as_root(["run", "3", "true"]) == 0 and clock.t == clock.zero


def test_says_so_if_nobody_else_watches(root, monkeypatch, capfd):
    monkeypatch.setattr(trial, "arm", lambda folder: False)
    assert trial.as_root(["try", write(root)]) == 0 and "no second service" in capfd.readouterr().out


def test_both_questions(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "session", lambda: (1000, 1000, {}, str(tmp_path)))
    monkeypatch.setattr(health, "owner", lambda *a, **k: 'warning\n{"screen":false,"locked":true}')
    assert health.alive() == set()  # the real question, and nobody there
    monkeypatch.setattr(health, "hyprland", lambda f: True)
    assert health.alive() == BOTH  # dark and locked is fine
    monkeypatch.setattr(health, "owner", lambda *a, **k: "")
    assert health.alive() == {"hyprland"}
    monkeypatch.setattr(health, "session", lambda: None)
    assert health.alive() == set()


def test_hyprland_answers_or_not(tmp_path):
    import socket
    import threading
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(tmp_path / ".socket.sock"))
        assert not health.hyprland(str(tmp_path), .1)  # nobody listens
        s.listen()
        assert not health.hyprland(str(tmp_path), .1)  # it is silent
        s.accept()[0].close()

        def answer():
            c = s.accept()[0]
            c.recv(20), c.sendall(b"fine"), c.close()
        threading.Thread(target=answer).start()
        assert health.hyprland(str(tmp_path), 2)


# The window ------------------------------------------------------------------

def until(what, seconds=5):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(.01)
    return what()


@pytest.mark.parametrize("how,when", [(signal.SIGHUP, "command"), (signal.SIGKILL, "command"), (signal.SIGHUP, "screen"), (signal.SIGKILL, "screen")])
def test_the_window_dies(box, how, when):  # noqa: F811
    """A real program in a real terminal of its own, which goes away."""
    pid, fd = pty.fork()
    if not pid:
        slow = "; sleep .2" if when == "command" else ""
        os.execv(sys.executable, [sys.executable, PRETEND, str(box), "run", "3", write(box) + slow])
    text = b""
    if when == "command":
        assert until(lambda: now(box) != OLD)
    else:
        while b"has to answer" not in text:
            text += os.read(fd, 1000)
    assert (box / "set/hypr/a.lua").read_text() == "x = 1\n"
    if how == signal.SIGHUP:
        os.close(fd)  # the terminal is gone, so the kernel hangs up
    else:
        os.kill(pid, how)
    os.waitpid(pid, 0)
    assert until(lambda: now(box) == OLD and not os.listdir(box / "root")), (box / "watch.log").read_text()
    assert "put back" in (box / "watch.log").read_text()


def test_the_second_service_leaves_a_passed_change_alone(box):  # noqa: F811
    assert subprocess.run([sys.executable, PRETEND, str(box), "run", "3", write(box)], capture_output=True).returncode == 0
    with open(box / "lock") as f:  # the second service is the last one to let go of everything
        fcntl.flock(f, fcntl.LOCK_EX)
    time.sleep(.1)
    assert now(box) == "x = 1\n" and (box / "watch.log").read_text() == ""


def test_the_second_service_is_not_in_the_way_of_the_next_change(root):
    assert trial.as_root(["run", "3", write(root)]) == 0
    held = trial.take(trial.LOCK)
    pid = os.fork()
    if not pid:
        signal.alarm(2)  # it must not wait for that lock
        os._exit(trial.watch(repair.steps(3)[0]))
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0
    os.close(held)


def test_marked_and_held_from_the_start(root, clock, monkeypatch):
    """The second service starts before the command, so by then there is a mark, and the lock is taken."""
    seen = []
    monkeypatch.setattr(trial, "arm", lambda f: seen.append((os.path.exists(f + "/pending"), trial.take(f + "/runner"))) or True)
    assert trial.as_root(["try", write(root)]) == 0 and seen == [(True, None)]


def test_waits_for_a_command_that_outlives_the_window(box):  # noqa: F811
    """Put back too early, and the rest of the command would change things afterwards."""
    go = f"trap '' HUP TERM; echo 1 > {box}/set/new; sleep .3; {write(box)}; touch {box}/over"
    p = subprocess.Popen([sys.executable, PRETEND, str(box), "run", "3", go], stdout=subprocess.DEVNULL)
    assert until((box / "set/new").exists)
    p.kill(), p.wait()
    assert until(lambda: (box / "over").exists() and not os.listdir(box / "root"))
    assert now(box) == OLD and not (box / "set/new").exists()


def test_only_one_puts_back(root, monkeypatch):
    folder = cut_off(root, finish=True)
    held = trial.take(folder + "/runner")
    assert trial.as_root(["try", "true"]) == trial.BUSY and now(root) == "x = 1\n"  # somebody has it
    os.close(held)
    trial.watch(folder)
    assert now(root) == OLD
    (root / "set/hypr/a.lua").write_text("x = 1\n")  # the same again, this time by the owner
    os.makedirs(folder)
    trial.watch(folder)
    assert now(root) == "x = 1\n"


def test_cut_off_while_putting_back(root, monkeypatch):
    folder = cut_off(root, "case-003-1")
    (root / "set/new").write_text("x")
    pid = os.fork()
    if not pid:  # a program of its own, because its locks have to go with it
        real, n = repair.restore, []
        repair.restore = lambda *a: os._exit(9) if n else n.append(1) or real(*a)
        trial.watch(folder)
        os._exit(0)
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 9
    assert (now(root) == OLD) != (not (root / "set/new").exists())  # one of the two is back
    assert os.path.exists(folder + "/pending")
    trial.as_root(["recover"])  # for example after a restart
    assert now(root) == OLD and not (root / "set/new").exists() and not repair.steps(3)


# A forced restart ------------------------------------------------------------

@pytest.mark.parametrize("finish", [False, True])
def test_put_back_at_the_next_start(root, finish):
    cut_off(root, "case-003-1", finish=finish)
    (root / "db.lck").touch()
    passed = cut_off(root, "case-004-1", text="x = 2\n", finish=True)
    trial.unmark(passed)
    (root / "set/hypr/a.lua").write_text("x = 1\n")
    assert trial.as_root(["recover"]) == 0
    assert now(root) == OLD and not repair.steps(3) and not (root / "db.lck").exists()
    (root / "set/hypr/a.lua").write_text("x = 2\n")
    assert trial.as_root(["recover"]) == 0 and now(root) == "x = 2\n" and len(repair.steps(4)) == 1  # its test was over


def test_a_leftover_goes_before_the_next_change(root):
    cut_off(root)
    assert trial.as_root(["run", "3", f"cp {root}/set/hypr/a.lua {root}/set/seen"]) == 0 and (root / "set/seen").read_text() == OLD


def test_copies_stay_if_the_notes_are_damaged(root, capfd):
    folder = cut_off(root)
    with open(folder + "/repair.json", "w"):
        pass
    assert trial.as_root(["recover"]) == 0 and "not everything" in capfd.readouterr().out
    assert open(f"{folder}/before{root}/set/hypr/a.lua").read() == OLD and trial.pending() == []


def test_a_starting_shell_is_not_killed(monkeypatch):
    c, killed = Clock(monkeypatch), []
    monkeypatch.undo()
    for life, n in ((lambda t: BOTH if t > 8 else {"hyprland"}, 0), (lambda t: {"hyprland"}, 1), (lambda t: set(), 1)):
        c.zero = c.t
        with monkeypatch.context() as m:
            m.setattr(health, "now", lambda: c.t)
            m.setattr(health, "sleep", c.sleep)
            m.setattr(health, "alive", lambda: set(life(c.t - c.zero)))
            m.setattr(health, "session", lambda: (1000, 1000, {}, ""))
            m.setattr(health, "owner", lambda *a, **k: "")
            m.setattr(health, "restart_shell", killed.append)
            health.mend(BOTH)
        assert len(killed) == n


def test_start_unit():
    assert rules.locked("/etc/systemd/system/nexus-check-recover.service")
    unit = pathlib.Path(__file__).parent.parent / "systemd/nexus-check-recover.service"
    assert f"{repair.ROOT}/*/pending" in unit.read_text() and "display-manager.service" in unit.read_text() and "as-root recover" in unit.read_text()


# One at a time ---------------------------------------------------------------

def test_one_change_at_a_time(root, capfd):
    held = trial.take(trial.LOCK)
    assert trial.busy()
    for what in (["run", "3", write(root)], ["try", write(root)], ["undo", "3"]):
        assert trial.as_root(what) == trial.BUSY
    assert now(root) == OLD and capfd.readouterr().out.count("Another change") == 3
    os.close(held)
    assert not trial.busy()
    with open(trial.DB, "w"):  # pacman works
        assert trial.as_root(["try", write(root)]) == trial.BUSY and now(root) == OLD
    assert trial.as_root(["try", write(root)]) == 0  # left by a crash


def test_the_lock_lasts_as_long_as_the_test(root, clock):
    seen = []
    clock.tick = lambda: seen.append(trial.busy())
    assert trial.as_root(["try", write(root)]) == 0 and seen and all(seen) and not trial.busy()


# The owner's part ------------------------------------------------------------

@pytest.fixture
def own(root, clock):
    folder = str(root / "copy")
    repair.keep(folder, [str(root / "set")])
    return folder


def at(clock, when, do):
    """Do something when the clock says so; the repair closes after ten minutes."""
    todo = {when: do}

    def tick():
        for t in [t for t in todo if clock.t - clock.zero >= t]:
            todo.pop(t)()
    clock.tick = tick
    return todo


def test_the_owners_part_is_put_back(root, clock, own):
    todo = at(clock, 100, lambda: (root / "set/hypr/a.lua").write_text("x = 1\n"))
    todo[600] = lambda: repair.finish(own)
    clock.life = lambda t: BOTH if now(root) == OLD else {"hyprland"}
    assert trial.guard(own) == 0 and now(root) == OLD
    assert clock.did[0] == "mend" and "your old settings" in clock.did[1] and len(clock.did) == 2


def test_the_agent_hears_it_once_and_may_try_again(root, clock, own):
    todo = at(clock, 10, lambda: (root / "set/hypr/a.lua").write_text("x = 1\n"))
    repair.ran(own, "echo 1")
    clock.life = lambda t: BOTH if now(root) == OLD else set()
    todo[300] = lambda: todo.update({9000: lambda: None})
    trial.guard(own, most=200)
    m = repair.read(own)
    assert m["state"] == "open" and m["commands"] == ["echo 1"]
    assert "stopped answering" in repair.check(own)[0][2] and not [x for x in repair.check(own) if x[0] == "FAIL"]
    (root / "set/hypr/a.lua").write_text("x = 3\n")
    assert dict(repair.undo(own)) == {str(root / "set/hypr/a.lua"): ""} and now(root) == OLD


@pytest.mark.parametrize("why", ["nothing changed", "screen was dead before", "short", "administrator at work"])
def test_the_owners_part_stays(root, clock, own, why):
    todo = at(clock, 100, lambda: why == "nothing changed" or (root / "set/hypr/a.lua").write_text("x = 1\n"))
    todo[600] = lambda: repair.finish(own)
    clock.life = {"screen was dead before": lambda t: set(), "short": lambda t: set() if 110 < t < 130 else BOTH}.get(why, lambda t: BOTH if t < 100 else set())
    held = trial.take(trial.LOCK) if why == "administrator at work" else None
    trial.guard(own)
    if held:
        os.close(held)
    assert clock.did == [] and (now(root) == OLD) == (why in ("nothing changed", "screen was dead before"))  # the second has nothing to watch for and ends


def test_the_administrators_trial_does_not_count(root, clock, own):
    """Silent for a minute because of the administrator's part, which is put back; the owner's part had nothing to do with it."""
    held, todo = trial.take(trial.LOCK), at(clock, 100, lambda: (root / "set/hypr/a.lua").write_text("x = 1\n"))
    todo[160] = lambda: os.close(held)
    todo[600] = lambda: repair.finish(own)
    clock.life = lambda t: set() if 100 < t < 170 else BOTH
    trial.guard(own)
    assert clock.did == [] and now(root) == "x = 1\n"


def test_asks_the_screen_only_after_a_change(root, clock, own):
    asked, todo = [], at(clock, 1000, lambda: (root / "set/hypr/a.lua").write_text("x = 1\n"))
    todo[3000] = lambda: repair.finish(own)
    clock.life = lambda t: asked.append(t) or BOTH
    trial.guard(own)
    assert len([t for t in asked if t]) < 20 and min(t for t in asked if t) >= 1000 and clock.t - clock.zero < 3010


def test_one_guard_for_each_repair(own, clock):
    held = trial.take(own + "/guard")
    assert trial.guard(own) == 0 and clock.t == clock.zero
    os.close(held)


def test_remember_starts_a_guard(own, monkeypatch):
    ran, late = [], []
    monkeypatch.setattr(shutil, "which", lambda x: "/usr/bin/" + x)
    monkeypatch.setattr(subprocess, "Popen", lambda c, **k: late.append(c))
    monkeypatch.setattr(subprocess, "run", lambda c, **k: ran.append(c) or subprocess.CompletedProcess(c, 0))
    repair.remember("/h/.local/state/faultguard/repairs/case-007")
    assert "--unit=nexus-check-faultguard-case-007" in ran[0] and "--user" in ran[0] and ran[0][-2] == "guard" and len(late) == 1
    monkeypatch.setattr(subprocess, "run", lambda c, **k: subprocess.CompletedProcess(c, 1))
    repair.remember("/h/.local/state/faultguard/repairs/case-007")
    assert late[-1][1] == "guard"


def test_commands(monkeypatch):
    got = []
    monkeypatch.setattr(trial, "guard", lambda f: got.append(f) or 0)
    monkeypatch.setattr(sys, "argv", ["nexus-check", "guard", "/x"])
    with pytest.raises(SystemExit):
        cli.main()
    assert got == ["/x"]


def test_settle_waits_for_pacman_before_killing(root, clock, monkeypatch):
    import json

    folder = cut_off(root, "try-install")
    with open(folder + "/pending", "w") as f:
        json.dump({"had": [], "pid": 424242, "born": "b1"}, f)
    alive = [True]
    events = []
    installing_until = clock.t + 75

    def fake_installing():
        if clock.t < installing_until:
            return True
        if "install_done" not in events:
            events.append("install_done")
        return False

    def fake_killpg(pid, sig):
        events.append(("killpg", sig, trial.installing()))
        if sig == signal.SIGTERM:
            alive[0] = False

    monkeypatch.setattr(trial, "installing", fake_installing)
    monkeypatch.setattr(trial, "born", lambda pid: "b1" if alive[0] and pid == 424242 else "")
    monkeypatch.setattr(os, "killpg", fake_killpg)
    monkeypatch.setattr(os, "kill", lambda pid, sig: events.append(("kill", sig, trial.installing())))
    trial.settle(folder)
    assert any(isinstance(e, tuple) and e[0] == "killpg" and e[1] == signal.SIGTERM for e in events)
    assert not any(isinstance(e, tuple) and e[2] for e in events), f"signaled while installing: {events}"
    assert events.index("install_done") < next(i for i, e in enumerate(events) if isinstance(e, tuple))

    folder2 = cut_off(root, "try-stuck")
    with open(folder2 + "/pending", "w") as f:
        json.dump({"had": [], "pid": 424243, "born": "b2"}, f)
    sent = []
    still_installing = [True]
    monkeypatch.setattr(trial, "installing", lambda: still_installing[0])
    monkeypatch.setattr(trial, "born", lambda pid: "b2" if pid == 424243 else "")
    monkeypatch.setattr(os, "killpg", lambda pid, sig: sent.append(("killpg", sig)))
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append(("kill", sig)))
    assert trial.settle(folder2) is None
    assert sent == [], f"must never signal while pacman installs: {sent}"
    assert os.path.exists(folder2 + "/pending"), "safety mark must stay while pacman is still installing"
    assert now(root) != OLD, "must not undo while pacman is still installing"
    assert trial.leftovers() is False
    still_installing[0] = False
    monkeypatch.setattr(trial, "born", lambda pid: "")
    assert trial.settle(folder2) == set()
    assert not os.path.exists(folder2 + "/pending") and now(root) == OLD


def test_ctrl_c_waits_for_pacman_before_killing(root, clock, monkeypatch, capfd):
    events = []
    installing_until = clock.t + 5

    def fake_installing():
        if clock.t < installing_until:
            return True
        if "install_done" not in events:
            events.append("install_done")
        return False

    class FakeProc:
        pid = 515151

        def __init__(self):
            self.done = False

        def poll(self):
            return 0 if self.done else None

        def wait(self, timeout=None):
            if timeout is None:
                raise KeyboardInterrupt
            return 0

    proc = FakeProc()

    def fake_killpg(pid, sig):
        events.append(("killpg", sig, trial.installing()))
        if sig == signal.SIGTERM:
            proc.done = True

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(trial, "installing", fake_installing)
    monkeypatch.setattr(os, "killpg", fake_killpg)
    monkeypatch.setattr(os, "kill", lambda pid, sig: events.append(("kill", sig, trial.installing())))
    assert trial.attempt(str(root / "root/try-int1"), "true") == repair.BAD
    assert any(isinstance(e, tuple) and e[0] == "killpg" and e[1] == signal.SIGTERM for e in events)
    assert not any(isinstance(e, tuple) and e[2] for e in events), f"signaled while installing: {events}"
    out1 = capfd.readouterr().out
    assert "pacman is still working" in out1 and "waiting" in out1

    proc2 = FakeProc()
    sent = []
    undid = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: proc2)
    monkeypatch.setattr(trial, "installing", lambda: True)
    monkeypatch.setattr(trial, "put_back", lambda f: undid.append(f) or [])
    monkeypatch.setattr(os, "killpg", lambda pid, sig: sent.append(("killpg", sig)))
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append(("kill", sig)))
    t0 = clock.t
    folder_int2 = str(root / "root/try-int2")
    assert trial.attempt(folder_int2, "true") == repair.BAD
    assert clock.t - t0 == 1200
    assert sent == [], f"must never signal while pacman installs: {sent}"
    assert undid == [], f"must not run put_back while pacman installs: {undid}"
    assert os.path.exists(folder_int2 + "/pending"), "safety mark must stay while pacman is still installing"
    out2 = capfd.readouterr().out
    assert out2.count("pacman is still working") == 1
    assert "once pacman exits" not in out2 and "watch service" in out2 and "restart" in out2


def test_ctrl_c_stops_command_after_long_pacman_wait(root, clock, monkeypatch, capfd):
    """If pacman finishes between 600 s and 1200 s after Ctrl+C, stop p BEFORE put_back()."""
    events = []
    installing_until = clock.t + 900

    def fake_installing():
        if clock.t < installing_until:
            return True
        if "install_done" not in events:
            events.append("install_done")
        return False

    class FakeProc:
        pid = 525252

        def __init__(self):
            self.done = False

        def poll(self):
            return 0 if self.done else None

        def wait(self, timeout=None):
            (root / "set/hypr/a.lua").write_text("x = 1\n")
            raise KeyboardInterrupt

    proc = FakeProc()
    real_put_back = trial.put_back

    def fake_killpg(pid, sig):
        events.append(("killpg", sig, trial.installing()))
        if sig == signal.SIGTERM:
            proc.done = True

    def wrapped_put_back(folder):
        events.append(("put_back", proc.poll()))
        return real_put_back(folder)

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(trial, "installing", fake_installing)
    monkeypatch.setattr(trial, "put_back", wrapped_put_back)
    monkeypatch.setattr(os, "killpg", fake_killpg)
    monkeypatch.setattr(os, "kill", lambda pid, sig: events.append(("kill", sig, trial.installing())))

    folder = str(root / "root/try-900")
    assert trial.attempt(folder, "true") == repair.BAD
    assert not any(isinstance(e, tuple) and e[0] in ("killpg", "kill") and e[2] for e in events)
    kill_idx = next(i for i, e in enumerate(events) if isinstance(e, tuple) and e[0] == "killpg" and e[1] == signal.SIGTERM)
    put_idx = next(i for i, e in enumerate(events) if isinstance(e, tuple) and e[0] == "put_back")
    assert events.index("install_done") < kill_idx < put_idx, f"expected install_done < kill < put_back: {events}"
    assert events[put_idx] == ("put_back", 0), f"p was still alive when put_back ran: {events}"
    assert now(root) == OLD
    assert not os.path.exists(folder + "/pending")
    out = capfd.readouterr().out
    assert out.count("pacman is still working") == 1


def test_keeps_pending_if_command_still_alive(root, clock, monkeypatch, capfd):
    """Neither attempt() nor settle() may undo or unmark while the command is still alive."""
    import json

    class UnkillableProc:
        pid = 535353

        def poll(self):
            return None

        def wait(self, timeout=None):
            (root / "set/hypr/a.lua").write_text("x = 1\n")
            raise KeyboardInterrupt

    undid = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: UnkillableProc())
    monkeypatch.setattr(trial, "installing", lambda: False)
    monkeypatch.setattr(trial, "put_back", lambda f: undid.append(f) or [])
    monkeypatch.setattr(os, "killpg", lambda pid, sig: None)
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    folder = str(root / "root/try-alive")
    assert trial.attempt(folder, "true") == repair.BAD
    assert undid == []
    assert os.path.exists(folder + "/pending")
    assert now(root) == "x = 1\n"
    out = capfd.readouterr().out
    assert "still running" in out and "pending" in out

    folder2 = cut_off(root, "try-settle-alive")
    with open(folder2 + "/pending", "w") as f:
        json.dump({"had": [], "pid": 545454, "born": "b3"}, f)
    monkeypatch.setattr(trial, "born", lambda pid: "b3" if pid == 545454 else "")
    assert trial.settle(folder2) is None
    assert undid == []
    assert os.path.exists(folder2 + "/pending")
    assert now(root) == "x = 1\n"


def test_tidy_keeps_finished_folder_while_pending(root):
    """tidy() must keep a folder with a pending mark even when repair.json state is not 'open'."""
    folder = cut_off(root, "try-tidy-pending", finish=True)
    assert repair.read(folder)["state"] == "done"
    trial.tidy(folder)
    assert os.path.exists(folder + "/pending"), "tidy must keep folder while pending mark exists"
    trial.unmark(folder)
    trial.tidy(folder)
    assert not os.path.exists(folder), "without pending mark, tidy should remove the finished try- folder"
