import json
import os
import pathlib
import socket
import subprocess
import sys
import threading

import pytest

from perfguard import detect, dispatch, redact
from perfguard.baseline import SEED, WEIGHTS, Baseline, Profile, penalty
from perfguard.throttle import Throttle
from perfguard.procs import Processes
from phone import redactor

ROOT = pathlib.Path(__file__).resolve().parent.parent
CALM = {"cpu": 0.5, "mem": 0, "io": 0.2, "gpu": 264, "ram": 4.0, "temp": 35, "fps": None, "ma": 240}


def test_perfect_phone_scores_100():
    r = Baseline().score("idle", CALM)
    assert (r["score"], r["drift"], r["worst"]) == (100, 0, None)
    assert sum(WEIGHTS.values()) == pytest.approx(1)


def test_penalty_shape():
    assert penalty(2, 2, 12) == 0 and penalty(7, 2, 12) == pytest.approx(.2) and penalty(12, 2, 12) == pytest.approx(.4)
    assert penalty(999, 2, 12) == 1 and penalty(None, 2, 12) == 0


def test_drift_math_and_one_bad_axis_is_not_averaged_away():
    b = Baseline()
    for axis, (ideal, limit) in SEED["idle"].items():
        r = b.score("idle", {**CALM, axis: limit})
        expected = round(100 * (1 - 0.6 * .4 - 0.4 * .4 * WEIGHTS[axis]))
        assert r["score"] == expected and r["drift"] == expected - 100 and r["worst"] == axis
        assert r["score"] < 80, axis


def test_calibration(tmp_path):
    b = Baseline(str(tmp_path / "baseline.json"))
    b.calibrate([{**CALM, "temp": 38, "cpu": 1}] * 6, "today")
    again = Baseline(str(tmp_path / "baseline.json"))
    assert again.targets["idle"]["temp"] == (38, 45) and again.targets["idle"]["cpu"] == (2, 12) and again.calibrated == "today"
    b.calibrate([{**CALM, "temp": 44}] * 6, "hot")
    assert b.targets["idle"]["temp"] == (39, 45)  # a hot phone does not become its own ideal
    with pytest.raises(ValueError, match="busy"):
        b.calibrate([{**CALM, "cpu": 50}] * 6, "x")


def test_profiles():
    p = Profile()
    soc = {"touch": 0, "screen": True, "cpu": {"load": 5}}
    assert p.update(0, soc) == "idle" and p.update(1, {**soc, "touch": 60}) == "interactive"
    assert p.update(20, soc) == "interactive" and p.update(40, soc) == "idle"
    hot = {**soc, "cpu": {"load": 70}}
    assert p.update(41, hot) == "idle" and p.update(52, hot) == "heavy"
    assert p.update(60, {**soc, "screen": False}) == "standby"


def test_playing_is_neither_idle_nor_standby():
    p, soc = Profile(), {"touch": 0, "screen": True, "cpu": {"load": 22}, "playing": True}
    assert p.update(0, soc) == "idle" and p.update(5, soc) == "idle" and p.update(10, soc) == "media"  # the sound of a message is over by then
    assert p.update(15, {**soc, "touch": 60}) == "media" and p.update(20, {**soc, "screen": False}) == "media"
    quiet = {**soc, "playing": False}
    assert p.update(28, quiet) == "media" and p.update(33, soc) == "media"  # between two videos
    assert p.update(60, quiet) == "idle"
    p.update(70, {**soc, "cpu": {"load": 60}})
    assert p.update(81, {**soc, "cpu": {"load": 60}}) == "heavy"


def test_what_counts_as_playing(tmp_path):
    from perfguard.soc import Soc
    from phone import Phone
    phone = Phone(tmp_path)
    phone.soc()
    chip, sound = "/sys/bus/platform/devices/aa00000.video-codec/power/runtime_status", "/proc/asound/card0/pcm0p/sub0/status"
    phone.put(chip, "suspended\n")
    soc = Soc(phone.fs)
    assert soc.sample(0)["playing"] is False  # no sound card yet
    phone.put(sound, "closed\n")
    assert soc.sample(1)["playing"] is False
    phone.put(sound, "state: RUNNING\nowner_pid   : 1\n")
    assert soc.sample(2)["playing"] is True
    phone.put(sound, "closed\n"), phone.put(chip, "active\n")
    assert soc.sample(3)["playing"] is True  # a video without sound


def group(name="app", **k):
    return {"key": name, "name": name, "unit": name + ".service", "pid": 7, "pids": 1, "cpu": 0, "gpu": 0, "io": 0, "rss": 100, "wake": 0, "impact": 0, "critical": False, **k}


def ctx(cpu=0, mem=0, io=0, gpu=264, temp=36, score=100, profile="idle", battery=None, groups=()):
    return {"psi": {"cpu": {"some": {"avg10": cpu}}, "memory": {"full": {"avg10": mem}}, "io": {"some": {"avg10": io}}}, "profile": profile,
            "soc": {"gpu": {"mhz": gpu}, "temp": {"soc": temp}}, "battery": battery or {"discharging": False, "rolling": {}}, "score": {"score": score},
            "groups": list(groups)}


def run(d, c, start, end):
    return [i for t in range(start, end) for i in d.step(t, c)]


def test_a_spike_is_not_an_incident():
    d = detect.Detector()
    assert not run(d, ctx(cpu=90, score=40), 0, 14) and d.pending(13)
    assert not run(d, ctx(), 14, 16) and not run(d, ctx(cpu=90, score=40), 16, 30)


def test_sustained_stall_names_the_culprit_once():
    d = detect.Detector()
    c = ctx(cpu=30, score=50, groups=[group("calm", cpu=3), group("hog", cpu=180)])
    found = run(d, c, 0, 1000)
    assert [(i["kind"], i["rule"], i["culprit"]["name"], i["value"]) for i in found] == [("PERF_SLOWDOWN", "cpu", "hog", 30)]


def test_cooldown_then_again():
    d, c = detect.Detector(), ctx(io=50, groups=[group("dd", io=90)])
    assert len(run(d, c, 0, 20)) == 1
    run(d, ctx(), 20, 25)
    assert not run(d, c, 25, 60)
    run(d, ctx(), 60, 400)
    assert len(run(d, c, 400, 420)) == 1


@pytest.mark.parametrize("change,rule,after", [
    (dict(mem=3), "memory", 15), (dict(io=16), "io", 15), (dict(temp=45), "thermal", 30), (dict(gpu=1050), "gpu", 30), (dict(score=79), "score", 15)])
def test_limits(change, rule, after):
    d = detect.Detector()
    assert not run(d, ctx(**change), 0, after)
    assert [i["rule"] for i in run(d, ctx(**change), after, after + 2)] == [rule]


def test_busy_graphics_are_fine_while_in_use():
    assert not run(detect.Detector(), ctx(gpu=1050, profile="interactive"), 0, 100)


# What the phone really measured on 1 January 2027, in Brave.
CHIP = dict(cpu=12.1, mem=0, io=0, gpu=264, ram=3.6, temp=42.1, fps=None, ma=790)
SOFTWARE = dict(cpu=5.92, mem=0, io=.15, gpu=264, ram=4, temp=46.5, fps=None, ma=1600)


def playing(live, wake, profile="media", unit="app-org.chromium.Chromium-9.scope"):
    score = Baseline().score(profile, live)["score"]
    bat = {"discharging": True, "rolling": {"active": live["ma"], "idle": live["ma"]}}
    c = ctx(cpu=live["cpu"], io=live["io"], gpu=live["gpu"], temp=live["temp"], score=score, profile=profile, battery=bat, groups=[group("brave", cpu=70, wake=wake, unit=unit)])
    return {i["rule"] for i in run(detect.Detector(), c, 0, 400)}


def test_a_healthy_video_is_no_case_and_a_bad_one_is():
    assert playing(CHIP, 1776, "idle") == {"cpu", "wakeups"} and playing(CHIP, 0, "idle") == {"cpu", "drain"}  # what it used to say
    assert not playing(CHIP, 1776) and not playing({**CHIP, "gpu": 1050}, 2328)
    assert {"thermal", "wakeups"} <= playing(SOFTWARE, 3768)
    assert playing({**CHIP, "cpu": 21}, 0) == {"cpu"}
    assert playing(CHIP, 849, unit="netd.service") == {"wakeups"}  # something else, behind the music


def test_a_warm_chip_after_the_screen_went_off():
    warm = ctx(score=79, profile="standby")
    assert not run(detect.Detector(), warm, 0, 300) and run(detect.Detector(), warm, 0, 302)


def test_idle_drain_and_wakeups_only_on_battery():
    bat = {"discharging": True, "rolling": {"idle": 600}}
    d = detect.Detector()
    assert not run(d, ctx(battery=bat, groups=[group(cpu=5)]), 0, 180)
    assert [i["rule"] for i in run(d, ctx(battery=bat, groups=[group(cpu=5)]), 180, 182)] == ["drain"]
    assert not run(detect.Detector(), ctx(battery=bat, profile="heavy"), 0, 400)
    noisy = [group("netd", wake=849)]
    found = run(detect.Detector(), ctx(battery={"discharging": True, "rolling": {}}, groups=noisy), 0, 300)
    assert [(i["rule"], i["value"], i["culprit"]["name"]) for i in found] == [("wakeups", 849, "netd")]
    assert not run(detect.Detector(), ctx(groups=noisy), 0, 300)


def test_standby_incident_needs_a_long_sure_measurement():
    w = {"discharging": True, "ma": 180.0, "error_ma": 20.0, "seconds": 1800, "wakeups": [["qcom-battmgr", 900, 1]], "irqs": []}
    i = detect.standby_incident(w)
    assert i["kind"] == "BATTERY_DRAIN" and i["culprit"]["name"] == "qcom-battmgr" and i["culprit"]["ma"] == 115
    for change in ({"seconds": 500}, {"ma": 110.0}, {"ma": None}, {"discharging": False}):
        assert detect.standby_incident({**w, **change}) is None


SECRETS = {
    "wlan0: 3c:28:6d:AA:bb:0c joined": "3c:28:6d", "imei: 356938035643809": "356938035643809", "modem 356938035643809 up": "356938035643809",
    "ssid=\"Home Net 5\" ok": "Home Net", "addr 192.168.1.44 up": "192.168.1.44", "10.0.0.7:8080": "10.0.0.7", "at 100.64.3.9.": "100.64.3.9",
    "fe80::1c2d:3eff:fe4a:5b6c/64": "1c2d", "2a01:5a8:30b:1234:aa:bb:cc:dd": "2a01", "call from +359 88 123 4567": "123 4567", "dial 0881234567 now": "0881234567",
    "/home/alice/.config/x": "alice", "alice logged in": "alice", "user=Alice;": "Alice", "SERIALNO=ab12cd34": "ab12cd34", "phone ZX9000FOO1 ready": "ZX9000FOO1",
    "joined CafeWifi!": "CafeWifi", "operator-name: Vodafone BG": "Vodafone", "token=abc.def-123": "abc.def", "Authorization: Bearer xyz123": "xyz123",
    "mail bob@example.org": "bob@example", "key sk-ant-abc123456789": "sk-ant", "http://u:pw@host/": "u:pw", "on Telco-X now": "Telco-X",
}


def test_service_names_are_not_addresses(phone):
    r = redactor(phone)
    assert r.text("wayland-wm@nexus-hyprland.desktop.service and bob@mail.org") == "wayland-wm@nexus-hyprland.desktop.service and [EMAIL]"


def test_redaction(phone):
    r = redactor(phone)
    for text, secret in SECRETS.items():
        assert secret not in r.text(text), (text, r.text(text))
    assert r.text("number 359881112223 on Cafe2") == "number [PHONE] on [NETWORK]"
    assert r.clean({"a": ["at /home/alice/x", 356938035643809, None]}) == {"a": ["at /home/[USER]/x", 356938035643809, None]}


def test_redaction_keeps_the_evidence(phone):
    r = redactor(phone)
    for s in ("[  123.456789] ufshcd-qcom 1d84000.ufshc: error 0x10", "2027-01-01 11:40:32 +0200", "kernel 7.3.0-rc6 PID 4182 849 wakes/s", "nexus-asteroids-rmtfs.service",
              "hyprland 0.57.2-6 1050000000 Hz", "std::vector at 00:11:22", "CPU0..7 @ 787200"):
        assert r.text(s) == s


def test_throttle_spares_the_phone_and_undoes_itself(phone, monkeypatch):
    nice = {}
    monkeypatch.setattr(os, "getpriority", lambda w, t: nice.get(t, 0))
    monkeypatch.setattr(os, "setpriority", lambda w, t, n: nice.__setitem__(t, n))
    phone.proc(300, "rmtfs", cgroup="/system.slice/r.service")
    phone.proc(400, "hog", cgroup="/system.slice/hog.service", runs={400: 1, 401: 1})
    phone.proc(410, "child", ppid=400, cgroup="/system.slice/hog.service")
    phone.put("/sys/fs/cgroup/system.slice/hog.service/cgroup.procs", "400\n410\n")
    phone.put("/sys/fs/cgroup/system.slice/hog.service/cpu.weight", "100\n")
    p = Processes(phone.fs)
    p.sweep(0)
    t = Throttle(p, str(phone.root))
    for pid, start, why in ((300, 0, "never throttled"), (400, 1, "ended"), (999, 0, "ended")):
        with pytest.raises(ValueError, match=why):
            t.apply(pid, start, 0)
    assert t.apply(400, 500, 0)["threads"] == 3 and nice == {400: 10, 401: 10, 410: 10}
    weight = phone.root / "sys/fs/cgroup/system.slice/hog.service/cpu.weight"
    assert weight.read_text() == "20"
    t.expire(1799)
    assert t.active
    t.expire(1800)
    assert not t.active and set(nice.values()) == {0} and weight.read_text() == "100"


@pytest.mark.parametrize("cmd", ["fastboot flash boot x.img", "sudo dd if=x of=/dev/sda4", "blockdev --setrw /dev/sda", "rmtfs -P -r", "rmtfs -rP",
                                 "export FD_MESA_DEBUG=gmem", "echo 1 > /sys/class/devfreq/3d00000.gpu/max_freq", "systemctl unmask rmtfs", "rm -rf /", "rm -rf /etc"])
def test_dangerous_commands_are_never_run(cmd, monkeypatch, capsys):
    monkeypatch.setattr(dispatch.subprocess, "run", lambda *a, **k: pytest.fail("ran"))
    assert dispatch.request(cmd) == 126 and dispatch.approve(cmd, "/none") == 126


def fake(folder, name, text):
    f = folder / name
    f.write_text(text)
    f.chmod(0o755)
    return f


def test_an_agent_gets_root_only_with_the_password(tmp_path, monkeypatch, capfd):
    """foot runs its command directly; sudo lets it through only when `ok` exists."""
    b = tmp_path / "bin"
    b.mkdir()
    fake(b, "sudo", f"""#!/bin/bash
[ "$1" = -k ] && exit; [ "$1" = -n ] && exit 1
[ -e {tmp_path}/ok ] || {{ echo "sudo: 3 incorrect password attempts" >&2; exit 1; }}
shift 2; exec "${{@//\\/usr\\/bin\\/nexus-check/{b}/nexus-check}}"
""")
    fake(b, "nexus-check", f'#!/bin/bash\n[ "$1 $2" = "as-root try" ] && touch {tmp_path}/tested && exec bash -c "$3"\n')
    fake(b, "foot", '#!/bin/bash\nwhile [ "$1" != perfguard ]; do shift; done; exec "$@"\n')
    fake(b, "perfguard", f"#!/bin/bash\nexec {sys.executable} -c 'import sys; sys.path.insert(0, \"{ROOT}\"); from perfguard.cli import main; main()' \"$@\" >/dev/null\n")
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    f = tmp_path / "made"
    assert dispatch.request(f"touch {f}; echo hello; exit 3") == 125 and not f.exists()
    assert "did not allow" in capfd.readouterr().out
    (tmp_path / "ok").touch()
    assert dispatch.request(f"touch {f}; echo hello; exit 3") == 3 and f.exists() and (tmp_path / "tested").exists()  # never past the checks
    assert capfd.readouterr().out == "hello\n"


def test_a_window_closed_halfway_is_not_a_no(tmp_path, monkeypatch, capfd):
    b = tmp_path / "bin"
    b.mkdir()
    fake(b, "sudo", '#!/bin/bash\n[ "$1" = -k ] && exit; [ "$1" = -n ] && exit 1\necho "${@: -1}"; sleep .3; kill -9 $PPID\n')
    fake(b, "foot", '#!/bin/bash\nwhile [ "$1" != perfguard ]; do shift; done; "$@"\n')
    fake(b, "perfguard", f"#!/bin/bash\nexec {sys.executable} -c 'import sys; sys.path[:0] = [\"{ROOT}\", \"{ROOT.parent}/nexus-check\"]; from perfguard.cli import main; main()' \"$@\" >/dev/null\n")
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert dispatch.request("true") == 65
    out = capfd.readouterr().out
    assert "being put back" in out and "did not allow" not in out


def test_a_command_cannot_hide_itself():
    assert dispatch.visible("rm x\x1b[2K\recho hi\n") == "rm x\\x1b[2K\\recho hi\n"


def test_own_settings_are_tested_before_a_case_may_close(tmp_path, monkeypatch, capsys):
    from nexuscheck import repair
    from perfguard import cli
    asked = []
    monkeypatch.setattr(cli, "rpc", lambda m, **k: asked.append(m) or {"case": 7, "prompt": "x"})
    monkeypatch.setattr(cli, "own_screen", lambda: None)
    monkeypatch.setattr(cli, "hyprctl", lambda *a: "")
    monkeypatch.setattr(cli.os, "execvp", lambda *a: None)
    monkeypatch.setattr(repair, "remember", lambda f: None)
    monkeypatch.setattr(repair.phone, "look", lambda: {"always": {"sleep": None}, "before": {}, "failed": []})
    f = tmp_path / ".config/hypr/a.lua"
    f.parent.mkdir(parents=True)
    f.write_text("x = 1\n")
    a = type("A", (), {"case": 7, "note": "Changed a.", "json": False})
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    cli.fix(a)
    f.write_text("x = {\n")
    with pytest.raises(SystemExit) as e:
        cli.done(a)
    assert "does not pass" in str(e.value) and "close_case" not in asked and "a.lua" in capsys.readouterr().out
    cli.undo(a)
    assert f.read_text() == "x = 1\n" and "put back" in capsys.readouterr().out
    f.write_text("x = {{\n")  # the same agent goes on: its second try is tested as well
    with pytest.raises(SystemExit):
        cli.done(a)
    f.write_text("x = 2\n")
    cli.done(a)
    assert asked[-1] == "close_case" and repair.read(cli.own_part(7))["state"] == "done"


@pytest.fixture
def window():
    p = subprocess.Popen(["sleep", "60"])
    yield p
    p.kill(), p.wait()


def test_one_repair_at_a_time(tmp_path, monkeypatch, capsys, window):
    from nexuscheck import repair, slot
    from perfguard import cli
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"case": k["case"], "prompt": "x"})
    monkeypatch.setattr(cli, "own_screen", lambda: None)
    hypr, told, started = [], [], []
    monkeypatch.setattr(cli, "hyprctl", lambda *a: hypr.append(a) or "")
    monkeypatch.setattr(cli, "toast", told.append)
    monkeypatch.setattr(repair, "remember", lambda f: None)
    monkeypatch.setattr(dispatch, "request", lambda c, *by: started.extend([*by, c]) or 0)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    real = cli.subprocess.Popen
    monkeypatch.setattr(cli.subprocess, "Popen", lambda a, **k: started.append(a[0]) or window if a[0] == "nexus-agent" else real(a, **k))
    A = lambda case, js=True, **k: type("A", (), {"case": case, "json": js, "note": "", **k})
    fault = tmp_path / ".local/state/faultguard/repairs/case-003"

    # FAULT_GUARD is at work: nothing starts, nothing is copied
    slot.take("FAULT_GUARD", 3, str(fault)), slot.hand_over(window.pid)
    for do in (lambda: cli.fix(A(7)), lambda: cli.fix(A(7, False)), lambda: cli.undo(A(7)), lambda: cli.run(A(7, command="true"))):
        with pytest.raises(SystemExit) as e:
            do()
        assert e.value.code == 75
    out = capsys.readouterr().out
    assert json.loads(out.splitlines()[0]) == {"event": "busy", "text": slot.words(slot.holder())} and "FAULT_GUARD" in told[0] and "FAULT_GUARD" in out.splitlines()[-1]
    assert started == [] and not os.path.exists(cli.own_part(7)) and "nexus-agent" in str(hypr)

    slot.release("FAULT_GUARD", 3)
    cli.fix(A(7))
    assert started == ["nexus-agent"] and json.loads(capsys.readouterr().out)["event"] == "handoff"
    assert slot.holder()["pid"] == window.pid and slot.holder()["case"] == 7
    with pytest.raises(SystemExit) as e:  # the same case again only brings the agent forward
        cli.fix(A(7))
    assert "already working on this case" in capsys.readouterr().out and started == ["nexus-agent"]
    with pytest.raises(SystemExit) as e:  # its own agent may go on
        cli.run(A(7, command="true"))
    assert e.value.code == 0 and started[-2:] == [("perfguard", "approve", "--case", "7"), "true"]  # its copies are kept
    cli.undo(A(7))
    assert slot.holder()["case"] == 7 and repair.read(cli.own_part(7))["state"] == "open"  # its agent is still there
    window.kill(), window.wait()
    cli.undo(A(7))
    assert slot.holder() is None


def test_something_else_is_changing_the_phone(tmp_path, monkeypatch, capsys):
    """The administrator's part says 75, and its sentence reaches the agent."""
    def foot(a, **k):
        with open(a[-2], "w") as f:
            json.dump({"approved": True, "code": 75, "output": "Something else is changing the phone.\n"}, f)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch.subprocess, "run", foot)
    assert dispatch.request("true") == 75 and "Something else" in capsys.readouterr().out and "75" in dispatch.fix_text(7)


def test_notes_join_the_question(tmp_path, monkeypatch):
    from perfguard import cli
    from perfguard.prompt import TASK
    (tmp_path / "n/x").mkdir(parents=True)
    (tmp_path / "n/x/SKILL.md").write_text("# X\n\n## Voxtype\n\n- voxtype window reads files for ever, mail me@example.org\n\n## Other\n\n" + "- filler about nothing much\n" * 40)
    q = "CONTEXT\n\nINCIDENT: cpu // Busy\n\nPRIMARY SUSPECT (x)\n- voxtype, unit a\n\n" + TASK
    assert cli.with_notes(q) == q  # no notes on this phone
    monkeypatch.setenv("NEXUS_NOTES", str(tmp_path / "n"))
    t = cli.with_notes(q)
    assert "reads files for ever" in t and "[EMAIL]" in t and t.endswith(TASK) and t.count(TASK) == 1


def test_another_agent_opens_by_itself(tmp_path, monkeypatch, capsys):
    (tmp_path / ".config/nexus").mkdir(parents=True)
    (tmp_path / ".config/nexus/agent").write_text("agy\n")
    started = []
    monkeypatch.setattr(dispatch.subprocess, "Popen", lambda a, **k: started.append(a))
    assert dispatch.send(7, "p", {"agentd_socket": "/none"}) == 0
    assert started == [["perfguard", "fix", "7"]] and lines(capsys) == [{"event": "handoff", "text": "agy"}]
    assert "first opinion" not in dispatch.fix_text(7) and "perfguard prompt 7" in dispatch.fix_text(7)


def lines(capsys):
    return [json.loads(x) for x in capsys.readouterr().out.splitlines()]


def test_dispatch_streams_from_claude_without_tools(tmp_path, monkeypatch, capsys):
    exe = tmp_path / "claude"
    exe.write_text("""#!/bin/bash
[ "$1" = --version ] && exit 0
printf '%s\\n' "$@" > "$0.args"; cat > "$0.in"
echo '{"type":"system"}'
echo '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"Root "}}}'
echo '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"cause"}}}'
echo '{"type":"result","is_error":false,"result":"Root cause"}'
""")
    exe.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert dispatch.send(4, "the prompt", {"claude": str(exe), "agentd_socket": str(tmp_path / "none")}) == 0
    assert [(x["event"], x["text"]) for x in lines(capsys)] == [("status", "sending to claude"), ("text", "Root "), ("text", "cause"), ("done", "")]
    args = (tmp_path / "claude.args").read_text().split("\n")
    assert args[args.index("--tools") + 1] == "" and (tmp_path / "claude.in").read_text() == "the prompt"
    assert (tmp_path / ".local/state/perfguard/answers/answer-004.md").read_text() == "Root cause\n"


def test_dispatch_prefers_the_nexus_agent_and_explains_failures(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = str(tmp_path / "a.sock")
    s = socket.socket(socket.AF_UNIX)
    s.bind(path), s.listen()

    def serve():
        c, _ = s.accept()
        c.recv(65536)
        c.sendall(b'{"event":"text","text":"hi"}\n{"event":"done"}\n')
        c.close()
    threading.Thread(target=serve).start()
    assert dispatch.send(1, "p", {"agentd_socket": path}) == 0
    assert [x["text"] for x in lines(capsys) if x["event"] == "text"] == ["hi"]
    shim = tmp_path / "shim"
    shim.write_text("#!/bin/sh\necho 'mise ERROR No version is set for shim: claude' >&2; exit 1\n")
    shim.chmod(0o755)
    assert dispatch.send(1, "p", {"agentd_socket": "/none", "claude": str(shim)}) == 1
    assert "not set up" in lines(capsys)[-1]["text"]


def test_blames_who_did_it_not_who_is_left():
    d = detect.Detector()
    g = lambda key, cpu: {"key": key, "name": key, "unit": key, "cpu": cpu, "io": 0, "rss": 9, "impact": cpu, "wake": 0, "gpu": 0}
    for t in range(0, 10, 2):
        d.remember(t, [g("hog", 700), g("window", 12)])
    for t in range(10, 20, 2):
        d.remember(t, [g("window", 15)])  # the hog has finished, the alarm is still to come
    assert d.blame([g("window", 15)], "cpu")["name"] == "hog" and d.blame([g("window", 15)], "cpu")["cpu"] == 700
    for t in range(20, 200, 2):
        d.remember(t, [g("window", 15)])
    assert d.blame([], "cpu")["name"] == "window" and {k for _, k in d.tally} == {"window"}
