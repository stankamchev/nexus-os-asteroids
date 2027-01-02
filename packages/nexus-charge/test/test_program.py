# SPDX-License-Identifier: MIT
"""The real program and the real command, on made-up files."""
import json
import os
import re
import socket
import subprocess
import sys
import time

import pytest

from nexuscharge import decide

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def soon(f):
    for _ in range(80):
        if f():
            return True
        time.sleep(.05)


@pytest.fixture
def running(phone):
    run = phone.root / "run/nexus-charge"
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(run / "sock")), s.listen(5)
    code = f"import sys; sys.path.insert(0, {TOP!r}); from nexuscharge.daemon import main; main()"
    p = subprocess.Popen(["sh", "-c", 'exec "$0" "$@" 3<&' + str(s.fileno()), sys.executable, "-IB", "-c", code, "--root", str(phone.root)], pass_fds=[s.fileno()])
    s.close()
    assert soon((run / "state.json").exists)
    yield phone, p, lambda *a: subprocess.run([sys.executable, "-I", TOP + "/bin/nexus-charge", *a], env={"NEXUS_CHARGE_RUN": str(run)}, capture_output=True, text=True)
    p.kill(), p.wait()


def test_program(running):
    phone, p, cmd = running
    goal = lambda: (phone.root / "sys/class/power_supply/qcom-battmgr-bat/charge_control_end_threshold").read_text()
    assert goal() == "80"
    r = cmd("limit", "85")
    assert r.returncode == 0 and r.stdout.startswith("Stops at 85%.") and goal() == "85"
    r = cmd("limit", "84")
    assert r.returncode == 1 and "I know" in r.stderr and goal() == "85"
    assert json.loads(cmd("status", "--json").stdout) == phone.state
    assert cmd("status").stdout.strip() == phone.state["text"]
    assert cmd().returncode == 2 and cmd("release").returncode == 2

    # A new alarm is noticed at once, and the wake-up is set in the kernel.
    alarm = time.time() // 60 * 60 + 20 * 3600
    timer = lambda: [int(m[1]) for n in os.listdir(f"/proc/{p.pid}/fdinfo") if (m := re.search(r"it_value: \((\d+)", open(f"/proc/{p.pid}/fdinfo/{n}").read()))]
    assert timer() == [0]
    new = phone.root / "run/nexus-alarm/x"
    new.write_text(json.dumps({"alarm": alarm}))
    os.rename(new, phone.root / "run/nexus-alarm/next.json")
    start = alarm - 1800 - decide.need(50, {})
    if start >= decide.evening(time.time()):
        assert soon(lambda: timer()[0] > 0) and abs(timer()[0] - (start - time.time())) < 5
    else:  # at this time of day 20 hours ahead is no morning
        time.sleep(.5)
        assert timer() == [0]

    # An AI or a broken program may send anything.
    for junk in b"", b"\xff" * 64, b"limit 80; reboot", b"now now":
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(phone.root / "run/nexus-charge/sock"))
            s.sendall(junk), s.shutdown(socket.SHUT_WR)
            assert s.recv(200).startswith(b"error")
    assert p.poll() is None and goal() == "85"

    # Off the cable it ends by itself, with the limit set for the next time.
    assert cmd("now").returncode == 0 and goal() == "100"
    (phone.root / "sys/class/power_supply/qcom-battmgr-usb/online").write_text("0")
    assert cmd("auto", "on").returncode == 0
    assert goal() == "100"
    assert p.wait(12) == 0 and goal() == "85" and phone.state["plugged"] is False


def test_not_running(tmp_path):
    r = subprocess.run([sys.executable, "-I", TOP + "/bin/nexus-charge", "now"], env={"NEXUS_CHARGE_RUN": str(tmp_path)}, capture_output=True, text=True)
    assert r.returncode == 1 and "does not answer" in r.stderr


def test_kernel_messages():
    from nexuscharge.daemon import read_news
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    b.setblocking(False)
    say = lambda *x: a.send(b"change@/devices/x\0ACTION=change\0" + b"".join(i + b"\0" for i in x))
    assert read_news(b) is None
    say(b"SUBSYSTEM=net")
    assert read_news(b) is None
    say(b"SUBSYSTEM=power_supply", b"POWER_SUPPLY_NAME=qcom-battmgr-usb", b"POWER_SUPPLY_ONLINE=1")
    say(b"SUBSYSTEM=power_supply", b"POWER_SUPPLY_NAME=qcom-battmgr-bat", b"POWER_SUPPLY_CAPACITY=80")
    assert read_news(b) == "charger" and read_news(b) is None
    say(b"SUBSYSTEM=power_supply", b"POWER_SUPPLY_NAME=qcom-battmgr-bat", b"POWER_SUPPLY_CAPACITY=80")
    assert read_news(b) == "battery"


def test_release(phone, monkeypatch):
    """What the removal of the package runs."""
    from nexuscharge import daemon
    monkeypatch.setattr(sys, "argv", ["nexus-charged", "release"])
    real = daemon.Phone
    monkeypatch.setattr(daemon, "Phone", lambda: real(str(phone.root)))
    phone.look()
    with pytest.raises(SystemExit) as e:
        daemon.main()
    assert e.value.code == 0 and phone.fw == (95, 100)
