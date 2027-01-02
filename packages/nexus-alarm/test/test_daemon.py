"""The real service and the real command, with stand-ins for everything that makes a noise."""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SINKS = [{"index": 1, "name": "bluez_output.headset", "mute": False, "volume": {"mono": {"value": 30000}}},
         {"index": 7, "name": "alsa_output.platform-sound.HiFi__Speaker__sink", "mute": True, "volume": {"front-left": {"value": 1000}, "front-right": {"value": 2000}}}]
EAR = [{"index": 7, "name": "alsa_output.platform-sound.HiFi__Earpiece__sink", "mute": False, "volume": {"mono": {"value": 1000}}}]
STANDIN = f"""#!{sys.executable} -I
import json, os, sys, time
t = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0])))
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(t + "/calls", "a") as f:
    f.write(json.dumps([name, *args]) + "\\n")
if os.path.exists(f"{{t}}/broken-{{name}}"):
    sys.exit(1)
if name == "pactl" and "list" in args:
    print(open(t + "/" + args[-1]).read())
elif name == "busctl":
    print(open(t + "/inhibitors").read())
elif name in ("pacat", "aplay"):
    while d := sys.stdin.buffer.read1(4800):
        with open(t + "/heard", "ab") as f:
            f.write(d)
        time.sleep(len(d) / 96000)
elif name == "systemd-inhibit":
    open(t + "/held", "w").close()
    sys.stdin.read()
    os.unlink(t + "/held")
"""


class Service:
    def __init__(self, t):
        self.t = t
        for d in ("run", "state", "share", "session/pulse", "bin"):
            os.makedirs(t / d)
        for n in ("pactl", "busctl", "pacat", "aplay", "alsaucm", "systemd-inhibit", "notify-send", "fbcli", "pw-play"):
            (t / "bin" / n).write_text(STANDIN)
            (t / "bin" / n).chmod(0o755)
        (t / "sinks").write_text(json.dumps(SINKS))
        (t / "sink-inputs").write_text('[{"index": 40, "sink": 7, "mute": false}, {"index": 41, "sink": 1, "mute": false}]')
        (t / "inhibitors").write_text("{}")
        (t / "session/pulse/native").touch()
        subprocess.run([sys.executable, HERE + "/assets/make-sound", str(t / "share/alarm.raw")], check=True)
        self.env = {"PATH": f"{t}/bin:/usr/bin", "NEXUS_ALARM_RUN": f"{t}/run", "NEXUS_ALARM_STATE": f"{t}/state", "NEXUS_ALARM_SHARE": f"{t}/share",
                    "NEXUS_ALARM_SESSION": f"{t}/session", "NEXUS_ALARM_UID": str(os.getuid())}
        self.p = None

    def start(self):
        self.p = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path[:0] = [{HERE!r}]; from nexusalarm.daemon import main; main()"], env=self.env, stderr=open(self.t / "log", "a"))
        self.until(lambda: (self.t / "run/next.json").exists())
        return self

    def do(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path[:0] = [{HERE!r}]; from nexusalarm.cli import main; main()", *args], env=self.env, capture_output=True, text=True, timeout=30)
        assert (r.returncode == 0) is ok, r.stderr
        assert "Traceback" not in r.stderr
        return r.stdout if ok else r.stderr

    def until(self, what, seconds=6):
        end = time.time() + seconds
        while not (r := what()):
            assert time.time() < end, "it did not happen: " + (self.t / "log").read_text()
            time.sleep(0.02)
        return r

    def file(self, name):
        try:
            return json.loads((self.t / "run" / name).read_text())
        except FileNotFoundError:
            return None

    def calls(self, name=None):
        try:
            c = [json.loads(x) for x in (self.t / "calls").read_text().splitlines()]
        except FileNotFoundError:
            return []
        return [x[1:] for x in c if x[0] == name] if name else c

    def heard(self):
        import array
        try:
            d = (self.t / "heard").read_bytes()
        except FileNotFoundError:
            return 0, 0
        a = array.array("h", d[:len(d) // 2 * 2])
        return len(a), max(map(abs, a), default=0)


@pytest.fixture
def s(tmp_path):
    s = Service(tmp_path)
    yield s
    if s.p and s.p.poll() is None:
        s.p.terminate()
        assert s.p.wait(10) == 0


def test_ring_and_stop(s):
    s.start()
    assert s.file("next.json") == {"alarm": None, "any": None}
    assert "Tea" in s.do("timer", "1", "--name", "Tea")
    assert s.file("next.json")["any"] and (s.t / "run/next.json").stat().st_mode & 0o777 == 0o644
    s.until(lambda: (s.t / "held").exists())  # awake before it rings
    r = s.until(lambda: s.file("ringing.json"))
    assert r["kind"] == "timer" and r["name"] == "Tea" and abs(r["at"] - time.time()) < 3
    s.until(lambda: s.heard()[0] > 30000)
    assert 0 < s.heard()[1] < 3000  # quiet at first
    speaker = SINKS[1]["name"]
    c = s.calls("pactl")
    assert ["set-sink-volume", speaker, "100%"] in c and ["set-sink-mute", speaker, "0"] in c
    assert ["set-sink-input-mute", "40", "1"] in c and ["set-sink-input-mute", "41", "1"] not in c
    assert "--device=" + speaker in s.calls("pacat")[0]
    assert s.calls("fbcli")
    s.do("stop")
    s.until(lambda: not (s.t / "held").exists())
    assert s.file("ringing.json") is None
    assert s.calls("pactl")[-3:] == [["set-sink-volume", speaker, "1000", "2000"], ["set-sink-mute", speaker, "1"], ["set-sink-input-mute", "40", "0"]]
    n = s.heard()[0]
    time.sleep(0.4)
    assert s.heard()[0] == n and not (s.t / "state/volume.json").exists()
    assert json.loads(s.do("list", "--json")) == []


def test_snooze(s):
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.file("ringing.json"))
    s.do("snooze", "5")
    assert s.file("ringing.json") is None and 290 < s.file("next.json")["any"] - time.time() <= 301
    s.do("stop")
    assert s.file("next.json")["any"] is None


def test_killed_while_ringing(s):
    """systemd starts it again: it goes on ringing, and the volume from before is not forgotten."""
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.heard()[0])
    s.p.send_signal(signal.SIGKILL)
    s.p.wait()
    s.start()
    s.until(lambda: len(s.calls("pacat")) == 2)
    assert s.file("ringing.json")
    s.do("stop")
    s.until(lambda: ["set-sink-volume", SINKS[1]["name"], "1000", "2000"] in s.calls("pactl"))


def test_call(s):
    (s.t / "inhibitors").write_text('[["sleep","Nexus calls","x","block"]]')
    (s.t / "sinks").write_text(json.dumps(EAR))
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.heard()[0] > 30000)
    assert s.heard()[1] < 2500
    assert not [c for c in s.calls("pactl") if c[0].startswith("set")]


def test_call_begins_while_it_rings(s):
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.heard()[0])
    (s.t / "inhibitors").write_text('[["sleep","Nexus calls","x","block"]]')
    (s.t / "sinks").write_text(json.dumps(EAR))
    s.until(lambda: len(s.calls("pacat")) == 2)
    assert "--device=" + EAR[0]["name"] in s.calls("pacat")[1] and "--property=node.dont-reconnect=true" in s.calls("pacat")[0]


def test_headphones_are_never_turned_up(s):
    (s.t / "sinks").write_text(json.dumps(SINKS[:1]))
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.calls("pacat"))
    assert not [c for c in s.calls("pactl") if c[0].startswith("set")]
    assert not [x for x in s.calls("pacat")[0] if x.startswith("--device")]


@pytest.mark.parametrize("broken, other", [(["pactl"], "pacat"), (["pacat"], "pw-play")])
def test_another_way(s, broken, other):
    for b in broken:
        (s.t / f"broken-{b}").touch()
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.calls(other))
    s.do("stop")


def test_without_a_session(s):
    (s.t / "session/pulse/native").unlink()
    s.start()
    s.do("timer", "1")
    s.until(lambda: s.calls("aplay"))
    s.until(lambda: s.heard()[0] > 30000)
    (s.t / "session/pulse/native").touch()  # the owner's session comes up and needs the speaker
    s.until(lambda: s.calls("pacat"))


def test_missed(s):
    (s.t / "state/state.json").write_text(json.dumps({"items": [], "last_id": 3, "notices": ["Missed alarm, 07:00"]}))
    (s.t / "session/pulse/native").unlink()
    s.start()
    assert not s.calls("notify-send")
    s.do("missed")
    assert s.calls("notify-send")[0][-1] == "Missed alarm, 07:00"
    s.do("missed")
    assert len(s.calls("notify-send")) == 1


def test_orders_and_bad_orders(s):
    s.start()
    s.do("add", "07:00", "--days", "mon,tue", "--name=--x; $(id)")
    a = json.loads(s.do("list", "--json"))
    assert set(a[0]) == {"id", "kind", "time", "days", "date", "name", "on", "next"} and a[0]["name"] == "--x; $(id)"
    assert s.file("next.json") == {"alarm": a[0]["next"], "any": a[0]["next"]}
    s.do("off", "1")
    assert s.file("next.json")["alarm"] is None
    s.do("on", "1")
    s.do("remind", "Call", "--at", "2090-01-01 10:00")
    assert "looks" not in s.do("add", "25:00", ok=False)
    assert "no number 77" in s.do("remove", "77", ok=False)
    s.do("remove", "1")
    import socket
    for bad in (b"\n", b"[]\n", b'{"do":"load"}\n', b'{"do":"add"}\n', b'{"do":"add","with":{"self":1}}\n', b'{"do":"remove","with":{"id":{}}}\n', b'{"do":"timer","with":{"seconds":1e99}}\n', b"\xff" * 9000):
        c = socket.socket(socket.AF_UNIX)
        c.connect(str(s.t / "run/socket"))
        c.sendall(bad)
        try:
            assert b"error" in c.recv(4096)
        except ConnectionResetError:  # not everything was read
            pass
        c.close()
    assert len(json.loads(s.do("list", "--json"))) == 1


def test_others_are_refused(s):
    s.env["NEXUS_ALARM_UID"] = "1"
    sys.path[:0] = [HERE]
    from nexusalarm import daemon
    class Strange:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def settimeout(self, n): pass
        def getsockopt(self, *a): import struct; return struct.pack("3i", 1, 4242, 4242)
        def sendall(self, d): self.said = d
    c = Strange()
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.uid, d.listener = 1, type("L", (), {"accept": lambda self: (c, None)})()
    d.accept()
    assert b"only the phone" in c.said


def test_ends_when_nothing_is_set(s):
    """Nothing set, nothing runs."""
    s.start()
    s.do("timer", "500")
    s.do("remove", "1")
    assert s.p.wait(14) == 0
    assert s.file("next.json") == {"alarm": None, "any": None}


def test_wake_up_timers(monkeypatch):
    """Two of them, 20 seconds apart. Nothing set means no timer, and no time is too far for the clock chip."""
    sys.path[:0] = [HERE]
    from nexusalarm.daemon import FAR, Waker
    w, now = Waker(), time.time()
    def left():
        return [round(os.timerfd_gettime(fd)[0]) for fd in w.fds]
    for when, want in ((now + 500, [480, 500]), (now + 10, [10, 10]), (None, [0, 0]), (now + 10 ** 11, [FAR - 20, FAR])):
        w.set(when and int(when), now)
        assert all(abs(a - b) <= 2 for a, b in zip(left(), want)), when
    assert os.timerfd_gettime(w.change)[0] > FAR


def test_waits_without_waking(s):
    s.start()
    s.do("add", "07:00", "--days", "mon")
    time.sleep(1)
    def switches():
        return [x for x in open(f"/proc/{s.p.pid}/status") if "ctxt" in x]
    before = switches()
    time.sleep(2)
    assert switches() == before


def test_never_full_straight_to_the_chip():
    import array
    import threading
    from nexusalarm import sound
    r, loud = sound.Ringer.__new__(sound.Ringer), {}
    r.sound, r.calling, r.began = array.array("h", [30000] * sound.CHUNK), False, time.monotonic() - 300
    r.user = type("Nobody", (), {"here": lambda self: False})()
    for bare in (True, False):
        off = threading.Event()
        r._write = lambda off, p, fd, data: (loud.__setitem__(bare, max(array.array("h", data))), off.set())
        r._feed(off, False, lambda **kw: subprocess.Popen(["cat"], stdout=subprocess.DEVNULL, **kw), bare=bare)
    assert loud == {True: 12000, False: 30000}
