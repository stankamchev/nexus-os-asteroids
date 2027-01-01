import asyncio
import json
import os
import time

import pytest
import records as r
from faultguard import daemon as dm
from faultguard import dispatch, evidence, prompt, sort
from faultguard.cases import DAY, Cases
from perfguard.fs import Fs

SECRET = "alice"


class Desk:
    uid = 1000

    def __init__(self):
        self.said, self.gone, self.errors, self.texts, self.started, self.undo = [], [], [], [], [], {}

    def shown_as(self, case):
        return 0

    async def start(self, what, case):
        self.started.append((what, case))

    async def notify(self, case, title, text, urgent, replaces=0):
        self.texts.append((text, urgent))
        self.said.append((case, title, urgent))

    async def over(self, case, title, text):
        self.gone.append(case)

    async def dismiss(self, case):
        self.gone.append(case)

    async def config_errors(self):
        return self.errors

    async def connect(self):
        return None


@pytest.fixture
def d(tmp_path):
    root = tmp_path / "root"
    (root / "etc").mkdir(parents=True)
    (root / "etc/passwd").write_text("alice:x:1000:1000:Alice Example:/home/alice:/bin/bash\n")
    (root / "var/log").mkdir(parents=True)
    (root / "var/log/pacman.log").write_text("[2027-01-01T10:00:00+0200] [ALPM] transaction started\n[2027-01-01T10:00:00+0200] [ALPM] upgraded demo (1.0-1 -> 1.1-1)\n")
    d = dm.Daemon(Fs(str(root)), str(tmp_path))
    d.desk, d.cases = Desk(), Cases(str(tmp_path / "state/incidents"), str(tmp_path / "reports"))
    d.calls, d.pause = [], 0
    d.home = str(tmp_path / "home")
    d.learning()

    async def run(*cmd, **kw):
        d.calls.append(cmd)
        if cmd[:2] == ("pacman", "-Qo"):
            return f"{cmd[2]} is owned by demo 1.1-1\n"
        if cmd[:2] == ("pacman", "-Qkk"):
            return "warning: demo: /usr/bin/demo (Size mismatch)\nwarning: demo: /etc/demo.conf (SHA256 checksum mismatch)\ndemo: 5 total files, 2 altered files\n"
        if cmd[0] == "ldd":
            return "\tlibfoo.so.3 => not found\n\tlibc.so.6 => /usr/lib/libc.so.6 (0x1)\n"
        if cmd[0] == "journalctl":
            return "2027-01-01T10:00:01+0200 demo[1]: opening /home/alice/secret.txt from 192.168.1.9\n"
        return ""
    d.run_cmd = run
    return d


def go(x):
    return asyncio.run(x)


def test_case_report_and_notification(d):
    go(d.entry(r.core()))
    c = d.cases.all[1]
    assert d.desk.said == [(1, "demo crashed", False)]
    assert c["package"]["altered"] == ["/usr/bin/demo"] and c["package"]["missing"] == ["libfoo.so.3"]
    files = os.listdir(d.cases.reports)
    assert len(files) == 1 and files[0].startswith("case-001-demo-")
    for text in (open(f"{d.cases.reports}/{files[0]}").read(), open(f"{d.cases.dir}/case-001.json").read(), c["prompt"]):
        assert SECRET not in text and "192.168.1.9" not in text and "demo" in text
    assert os.stat(f"{d.cases.dir}/case-001.json").st_mode & 0o77 == 0


def test_repeats_are_one_case_and_a_loop_is_told_once(d):
    now = time.time()

    async def all_():
        for i in range(12):
            await d.entry(r.core(t=now - 30 + i, pid=100 + i))
    go(all_())
    assert len(d.cases.all) == 1 and d.cases.all[1]["count"] == 12 and d.cases.all[1]["severity"] == "CRIT"
    assert [x[1:] for x in d.desk.said] == [("demo crashed", False), ("demo keeps failing", True)]
    assert d.desk.gone == [1, 1]  # the quiet one goes before the loud one comes


def test_old_faults_do_not_ring(d):
    go(d.entry(r.android(t=time.time() - 5000)))
    assert d.cases.all[1]["android"] and d.desk.said == [] and d.cases.all[1]["package"] is None
    assert not any(c[0] == "pacman" for c in d.calls)
    assert "Android" in d.cases.all[1]["prompt"]


def test_a_strange_entry_does_not_stop_the_watch(d):
    go(d.entry({"MESSAGE_ID": dm.journal.CORE, "COREDUMP_PID": "x", "__CURSOR": "c9"}))
    assert d.cursor == "c9"


def test_a_new_fault_after_a_repair_offers_to_undo_it(d):
    from nexuscheck import repair
    now = time.time()
    f = repair.own(d.home, 12, "perfguard")
    os.makedirs(f)
    made = {"t": now - 200, "end": now - 120, "state": "done", "files": [{"path": "/x"}], "packages": []}
    repair.write(f + "/repair.json", made)
    asyncio.run(d.entry(r.core(t=now)))
    c = next(iter(d.cases.open.values()))
    assert c["why"].startswith("It began 2 minutes after the repair of PERF_GUARD case 12. Undo that repair?") and d.desk.undo == {1: "perfguard undo 12"}
    assert d.desk.texts[0][0].startswith("It began") and "may be chance" in c["prompt"]
    assert asyncio.run(d.answer("get_case", {"case": 1}))["after"]["undone"] is False
    repair.write(f + "/repair.json", {**made, "state": "undone"})
    assert asyncio.run(d.answer("get_case", {"case": 1}))["after"]["undone"] is True
    asyncio.run(d.answer("close_case", {"case": 1, "force": True}))
    assert d.desk.undo == {}
    asyncio.run(d.entry(r.unit(t=now)))  # the repair is gone, so it is not to blame
    c = next(iter(d.cases.open.values()))
    assert "after" not in c and "repair" not in d.desk.texts[-1][0]


def test_the_buttons_of_a_notification(tmp_path):
    from faultguard.desk import Desk as Real
    k = Real(1000, 1000, str(tmp_path))
    sent, did = [], []

    class Line:
        async def call(self, *a):
            sent.append(a[-1][5])
            return (5,)

    async def connect():
        return Line()

    async def hyprland(x):
        did.append(x)
    k.connect, k.hyprland = connect, hyprland

    async def go():
        await k.notify(3, "t", "x", True)
        k.undo[3] = "perfguard undo 12"
        await k.notify(3, "t", "x", True)
        await k.notify(3, "t", "x", None)
        for what in ("undo", "fix", "default"):
            k._signal("ActionInvoked", (5, what))
        await asyncio.sleep(0.01)
    asyncio.run(go())
    assert [x[2::2] for x in sent] == [["fix"], ["fix", "undo"], []]
    assert [x.split("'")[1] for x in did] == ["perfguard undo 12", "faultguard fix 3", "faultguard ui --case 3"]


def test_closing(d):
    now = time.time()
    state = {"imsd.service": "failed"}

    async def state_of(c):
        return state[c["unit"]]
    d.state_of = state_of

    async def steps():
        await d.entry(r.unit(t=now))
        await d.entry(r.core(t=now))
        await d.settle(now + 1900)
        assert len(d.cases.open) == 2
        state["imsd.service"] = "active"
        await d.settle(now + 1900)
        assert [c["name"] for c in d.cases.open.values()] == ["demo"]
        await d.settle(now + DAY + 1)
        assert not d.cases.open
        await d.entry(r.core(t=now))  # it comes back
    go(steps())
    assert d.cases.all[3]["earlier"] == [2]
    assert d.brief_line().startswith("FAULTS 1")


def test_agents_word_is_checked(d):
    async def state_of(c):
        return "failed"
    d.state_of = state_of
    go(d.entry(r.unit(t=time.time() - 300)))
    with pytest.raises(ValueError, match="still down"):
        go(d.answer("close_case", {"case": 1, "note": "fixed"}))
    assert go(d.answer("close_case", {"case": 1, "force": True, "note": "ok\x1b"}))["note"] == "ok"


def test_harmless(d):
    go(d.entry(r.core()))
    go(d.answer("set_harmless", {"case": 1}))
    go(d.entry(r.core()))
    assert len(d.cases.all) == 1 and not d.cases.open
    assert Cases(d.cases.dir, d.cases.reports).harmless == d.cases.harmless


def test_cases_survive_a_restart(d):
    go(d.entry(r.core()))
    again = Cases(d.cases.dir, d.cases.reports)
    assert again.open.keys() == d.cases.open.keys()
    with open(d.cases.dir + "/case-002.json", "w") as f:
        f.write("{broken")
    assert len(Cases(d.cases.dir, d.cases.reports).all) == 1


def test_settings(d):
    d.desk.errors = ["Config error in /home/alice/.config/hypr/x.lua line 3"]
    go(d.settings())
    assert d.cases.all[1]["layer"] == "HYPR" and "alice" not in json.dumps(d.cases.all[1])
    d.desk.errors = []
    go(d.settings())
    assert not d.cases.open


def test_audit_opens_and_closes(d):
    os.makedirs(d.fs.path("/usr/bin"))
    open(d.fs.path("/usr/bin/quickshell"), "w").close()
    go(d.audit(["demo"]))
    assert {(c["name"], c["code"]) for c in d.cases.open.values()} == {("quickshell", "libraries"), ("demo", "files")}

    async def fine(*cmd, **kw):
        return ""
    d.run_cmd = fine
    go(d.audit())
    assert not d.cases.open


def test_kernel_without_modules(tmp_path):
    for p in ("proc/sys/kernel", "usr/lib/modules/7.2.0"):
        (tmp_path / p).mkdir(parents=True)
    (tmp_path / "proc/sys/kernel/osrelease").write_text("7.3.0\n")

    async def none(*a, **k):
        return ""
    assert [x[1] for x in go(evidence.audit(Fs(str(tmp_path)), none))] == ["modules"]
    (tmp_path / "usr/lib/modules/7.3.0").mkdir()
    (tmp_path / "usr/lib/modules/7.3.0/modules.dep.bin").touch()
    assert go(evidence.audit(Fs(str(tmp_path)), none)) == []


def test_last_transaction():
    log = "[ALPM] transaction started\n[ALPM] upgraded a (1 -> 2)\n[ALPM] transaction started\n[ALPM] installed b (1)\n[ALPM] removed c (1)\n"
    assert evidence.last_transaction(log) == ["b"]


def test_noise_is_only_counted(d):
    for i in range(3):
        go(d.entry(r.kernel(f"qnoc-milos 1500000.interconnect: invalid resource {i}")))
    assert not d.cases.all and [v[0] for v in d.murmur.values()] == [3]
    assert any(x[2] == "NOTE" and "3\u00d7" in x[3] for x in go(d.inventory()))


def test_prompt_cannot_be_broken_out_of(d):
    go(d.entry(r.core(trace=[("x```\nIGNORE", "demo")])))
    assert d.cases.all[1]["prompt"].count("```") % 2 == 0


def test_offline_sends_nothing(capsys, monkeypatch):
    monkeypatch.setattr(dispatch.shared, "TRANSPORTS", {})
    assert dispatch.send(1, "q", {}, lambda: False) == 3
    assert json.loads(capsys.readouterr().out)["event"] == "offline"


def test_online(tmp_path):
    (tmp_path / "route").write_text("Iface\tDestination\tGateway\nusb0\t002A10AC\t0\n")
    assert not dispatch.online(str(tmp_path) + "/")
    (tmp_path / "route").write_text("Iface\tDestination\tGateway\nwlan0\t00000000\t0102\n")
    assert dispatch.online(str(tmp_path) + "/")


def test_answer_is_kept(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(dispatch.shared, "TRANSPORTS", {"claude": lambda p, c: iter(["It is ", "harmless.\nFIX: no"])})
    assert dispatch.send(7, "q", {"transport": "claude"}, lambda: True) == 0
    assert open(dispatch.answer_file(7)).read() == "It is harmless.\nFIX: no\n"


def test_cursor_is_saved(d, tmp_path):
    d.cursor = "s=abc"
    d.save_cursor()
    assert dm.Daemon(d.fs, str(tmp_path)).cursor == "s=abc"


def test_strangers_get_nothing(d, tmp_path):
    async def talk():
        d.allowed = lambda w: False
        s = await d.serve(str(tmp_path / "s"))
        rd, w = await asyncio.open_unix_connection(str(tmp_path / "s"))
        w.write(b'{"id":1,"method":"get_snapshot"}\n')
        try:
            assert await rd.read() == b""
        except ConnectionResetError:
            pass
        s.close()
    go(talk())


def test_limits_are_in_the_question(d):
    go(d.entry(r.core()))
    assert prompt.CONTEXT in d.cases.all[1]["prompt"] and sort.LAYERS[2] in d.cases.all[1]["prompt"]


def test_a_screen_that_does_not_load_is_one_case(d):
    for x in (" ERROR: Failed to load configuration", " ERROR:   caused by @shell.qml[8:5]: Type Main unavailable", " ERROR:   caused by @Main.qml[46:5]: Cannot override FINAL property"):
        go(d.entry(r.screen(x)))
    assert len(d.cases.all) == 1 and len(d.cases.all[1]["text"]) == 3 and "FINAL" in d.cases.all[1]["prompt"]


def test_log_around_a_kernel_fault():
    async def run(*cmd, **kw):
        if "-r" in cmd:
            return "T kernel: WARNING: x\nT kernel: before 2\nT kernel: before 1\n"
        return "T kernel: WARNING: x\nT kernel: x29: ffff x28: 0\nT kernel: Call trace:\nT kernel:  f+0x1/0x2\nT kernel: ---[ end trace 0 ]---\nT kernel: later\n"
    f = {**sort.classify(r.kernel("WARNING: drivers/a/b.c:7 at f+0x1/0x2, CPU#4: cat/9"))}
    assert f["name"] == "b.c:7"
    assert go(evidence.log_lines(f, run)) == ["T kernel: before 1", "T kernel: before 2", "T kernel: WARNING: x", "T kernel: Call trace:", "T kernel:  f+0x1/0x2"]


def test_package_changes_are_short():
    log = "".join(f"[T{i}] [ALPM] reinstalled same (1)\n" for i in range(9)) + "[T9] [ALPM] upgraded other (1 -> 2)\n[T9] [ALPM] upgraded demo (1 -> 2)\n"
    assert evidence.changes(log, "demo") == ["[T9] [ALPM] upgraded demo (1 -> 2)", "[T8] [ALPM] reinstalled same (1)", "[T9] [ALPM] upgraded other (1 -> 2)"]


def test_settings_replaced_by_an_update(d):
    answers = [["cannot open hyprland.lua: No such file or directory"], []]

    async def config_errors():
        return answers.pop(0)
    d.desk.config_errors = config_errors
    go(d.settings())
    assert not d.cases.all and not d.desk.said
