import json
import os
import socket
import subprocess
import threading
import time

import pytest
import records as r
from faultguard import journal, sort, stuck
from test_daemon import d, go  # noqa: F401

TRACE = """PID 7 - process
TID 7:
#0  0x0000ffff952a1c6c
#1  0x0000ffff95295074 ioctl
#2  0x0000ffff952950b8 __pthread_cond_wait
#3  0x0000ffff952fea20 fd_fence_wait
#4  0x0000ffff96d5cf24 - 1 CHyprOpenGLImpl::end()
TID 8:
#0  0x0000ffff952a1c6c other
"""


@pytest.fixture
def server(tmp_path):
    made = []

    def make(answer):
        path = str(tmp_path / f"s{len(made)}")
        s = socket.socket(socket.AF_UNIX)
        s.bind(path)
        s.listen(5)
        made.append(s)
        if answer:
            threading.Thread(target=lambda: s.accept()[0].sendall(b"hello"), daemon=True).start()
        return path
    yield make
    for s in made:
        s.close()


def test_answering_silent_and_gone_are_three_things(server, tmp_path):
    assert stuck.compositor(server(True), .5) is True
    assert stuck.compositor(server(False), .1) is False
    assert stuck.compositor(str(tmp_path / "none"), .1) is None


def test_screens(tmp_path, monkeypatch):
    fake = tmp_path / "quickshell"
    env = {"PATH": f"{tmp_path}:/usr/bin"}
    monkeypatch.setenv("PATH", env["PATH"])
    for body, want in (('echo \'{"screen":true}\'', True), ("echo No running instances", None), ("exec sleep 5", False)):
        fake.write_text("#!/bin/sh\n" + body + "\n")
        fake.chmod(0o755)
        assert stuck.screens({}, env, .4) is want


def test_stuck_only_if_it_never_answers():
    for answers, want in (([False, False, False], True), ([False, False, True], False), ([None, None, None], False), ([True], False)):
        it = iter(answers)
        assert stuck.silent(lambda: next(it)) is want


def test_place_is_the_main_thread_and_no_waiting_call():
    assert stuck.place(TRACE) == "fd_fence_wait"
    assert stuck.place("") == "" and stuck.place("TID 7:\n#0  0x1 ppoll\nTID 8:\n#0  0x1 other\n") == ""


def test_evidence_of_a_real_program_and_end(tmp_path):
    p = subprocess.Popen(["sleep", "60"])
    short, full, where = stuck.evidence("sleep", p.pid)
    assert "12 seconds" in short[0] and "0% of a processor core" in short[1] and str(p.pid) in short[2]
    path = stuck.keep(full, str(tmp_path / "stuck"))
    assert "== threads" in open(path).read() and os.stat(tmp_path / "stuck").st_mode & 0o77 == 0
    threading.Thread(target=p.wait, daemon=True).start()
    stuck.end(p.pid)
    assert not os.path.exists(f"/proc/{p.pid}")


def test_only_the_last_files_stay(tmp_path):
    for n in range(14):
        (tmp_path / f"20260101-0000{n:02d}.txt").write_text("x")
    stuck.keep(["new"], str(tmp_path))
    assert len(list(tmp_path.glob("*.txt"))) == stuck.KEEP


def line(name="Hyprland", t=None, unit=journal.STUCK):
    return {**r.at(t or time.time()), "_SYSTEMD_UNIT": unit, "PRIORITY": "6", "MESSAGE": "STUCK " + json.dumps({"name": name, "frame": "fd_fence_wait", "text": ["Main thread: 7"]})}


def test_sorting():
    f = sort.classify(line())
    assert (f["layer"], f["name"], f["code"], f["frame"], f["severity"]) == ("HYPR", "Hyprland", "stuck", "fd_fence_wait", "CRIT")
    assert "started again" in sort.classify(line("quickshell"))["why"] and "started again" not in f["why"]
    assert sort.classify(line(unit="other.service")) is None
    assert sort.classify({**line(), "MESSAGE": "Finished."}) is None


class System:
    sock = True

    def __init__(self):
        self.calls = []

    async def call(self, *a):
        self.calls.append(a[3:])


def press(t=None, unit="systemd-logind.service"):
    return {**r.at(t or time.time()), "_SYSTEMD_UNIT": unit, "PRIORITY": "6", "MESSAGE": journal.POWER}


def test_a_press_starts_the_check_an_old_one_does_not(d):  # noqa: F811
    d.system = System()
    go(d.entry(press(time.time() - 300)))
    go(d.entry(press(unit="demo.service")))
    assert d.system.calls == []
    go(d.entry(press()))
    assert d.system.calls == [("StartUnit", "ss", ("faultguard-stuck.service", "replace"))]
    d.system = None
    go(d.entry(press()))


def test_told_once_after_the_restart(d):  # noqa: F811
    (os.makedirs(d.fs.root + "/proc", exist_ok=True))
    up = lambda s: open(d.fs.root + "/proc/uptime", "w").write(f"{s} 1\n")
    go(d.entry(line(t=time.time() - 100)))
    d.desk.said.clear()
    up(5000)  # still the same start
    go(d.missed())
    assert d.desk.said == []
    up(30)
    go(d.missed())
    go(d.missed())
    assert d.desk.said == [(1, "The screen was stuck", True)] and "before the phone was restarted" in d.desk.texts[-1][0]
    go(d.entry(line("quickshell")))
    assert "told" not in d.cases.all[2]
