from nexuscheck import phone

FINE = {"always": {"sleep": None, "graphics limit": None}, "before": {"sound": None, "ssh": "off"}, "failed": ["a.service"]}


def test_only_what_got_worse_counts():
    assert phone.compare(FINE, FINE) == []
    now = {"always": {"sleep": "wrong", "graphics limit": "?"}, "before": {"sound": "gone", "ssh": "off"}, "failed": ["a.service", "b.service"]}
    found = phone.compare(FINE, now)
    assert [(x[0], x[1]) for x in found] == [("FAIL", "sleep"), ("note", "graphics limit"), ("FAIL", "sound"), ("FAIL", "b.service")]


def test_without_an_earlier_look_everything_counts():
    assert [x[1] for x in phone.compare(None, FINE)] == ["ssh", "a.service"]


def test_looks_on_any_computer():
    r = phone.look()
    assert set(r) == {"always", "before", "failed"} and all(v is None or isinstance(v, str) for k in ("always", "before") for v in r[k].values())


def test_looks_see_trouble(tmp_path, monkeypatch):
    for n, ro in zip(("modemst1", "modemst2", "fsg", "fsc"), "1101"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "uevent").write_text(f"PARTNAME={n}\n")
        (tmp_path / n / "ro").write_text(ro)
    (tmp_path / "max").write_text("1150000000\n")
    monkeypatch.setattr(phone.glob, "glob", lambda p: [str(tmp_path / "max")] if "devfreq" in p else [str(x) for x in tmp_path.glob("*/uevent")])
    assert "read-only" in phone.modem_storage() and "1050" in phone.graphics_limit()
    (tmp_path / "fsg/ro").write_text("1")
    (tmp_path / "max").write_text("1050000000\n")
    assert phone.modem_storage() is None and phone.graphics_limit() is None
    (tmp_path / "fsg/uevent").unlink()
    assert phone.modem_storage()  # one is missing
    monkeypatch.setattr(phone, "out", lambda *a, **k: "SuspendState=mem\nMemorySleepMode=s2idle")
    assert phone.sleep()


def test_root_is_not_asked_about_the_owners_session(monkeypatch):
    asked = []
    monkeypatch.setattr(phone, "out", lambda *a, **k: asked.append(a) or "")
    monkeypatch.setattr(phone.os, "geteuid", lambda: 0)
    r = phone.look()
    assert {r["before"][k] for k in ("sound service", "sound", "screen", "shell")} == {"?"} and r["always"]["graphics settings"] == "?"
    assert not any("--user" in a or a[0] in ("wpctl", "hyprctl", "nexus-ipc") for a in asked)


def test_answers_come_in_utf8():
    assert phone.out("sh", "-c", "echo $LC_ALL") == "C.UTF-8"
