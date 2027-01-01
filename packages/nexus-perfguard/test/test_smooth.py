import asyncio
import json
import os
import struct

import pytest

from perfguard import smooth
from perfguard.smooth import Smooth, Stroke
from test_daemon import daemon, fill

IDLE, CPU, APP = {"span": .05}, {"span": .05, "cpu": .04}, {"span": .05, "app": .045}


def play(text, load=APP, down=True, s=None, moves=6):
    """Each character is one look: the number of pictures in 50 ms."""
    s = s or Stroke()
    for c in text:
        s.step(.05, int(c), moves if down else 0, down, load)
    return s


def test_smooth_scrolling_loses_nothing():
    s = play("0006656666566665")
    assert s.lost == 0 and s.holes == 0 and s.time == pytest.approx(.65) and s.frames == 75  # the wait for the first picture is not motion


def test_holes_count_only_with_a_cause():
    assert play("66600660666", CPU).lost == pytest.approx(.15) and play("66600660666", CPU).holes == 2
    assert dict(play("66600660666", CPU).why).keys() == {"cpu"} and dict(play("6600666").why).keys() == {"app"}
    s = play("66600000000666", IDLE)  # the end of the list: nothing moves and nobody works
    assert s.lost == 0 and s.time == pytest.approx(.3)


def test_a_resting_finger_is_no_stutter():
    s = play("666")
    play("0000", s=s, moves=0)
    play("666", s=s)
    assert s.lost == 0
    assert play("6660000").lost == 0  # it never went on


def test_slow_pictures_count_where_fast_ones_were_possible():
    assert play("66222266", CPU).lost == pytest.approx(4 * .05 * 2 / 3)
    assert play("1212121212", CPU).lost == 0  # a film at 30 pictures a second


def test_half_speed_all_the_time_is_a_case_without_a_single_hole():
    m, text = Smooth(), "6654" + "3433335333" * 7
    f = m.add(0, "a", "A", play(text, CPU), {"a": 1})
    assert f["holes"] == 0 and f["lost"] >= 30 and f["fps"] < 75 and f["cause"] == "cpu"
    assert m.add(0, "b", "B", play(text, IDLE), {"b": 1}) is None  # a slow finger draws less, and nobody is to blame
    assert m.add(0, "c", "C", play("6654" + "5556455654" * 7, CPU), {"c": 1}) is None


def test_the_glide():
    s = play("666666")
    play("66006666", s=s, down=False)
    assert s.lost == pytest.approx(.1) and s.holes == 1
    late = play("666666")
    play("6600100", s=late, down=False)  # a picture on the page arrived later
    assert late.lost == 0
    tap = play("0", moves=0)
    play("660000666", s=tap, down=False)  # an app opens
    assert tap.time == 0 and tap.over(False)
    play("0" * 13, s=s, down=False)
    assert s.over(False)


def test_judged_over_a_minute_and_forgotten():
    m = Smooth()
    bad = lambda: play("6660066006600666" * 2, CPU)
    assert m.add(0, "a", "A", bad(), {"a": 1}) is None  # too little to judge
    found = [m.add(i, "a", "A", bad(), {"a": 1, "h": 3}) for i in (1, 2)][-1]
    assert found["cause"] == "cpu" and found["busiest"] == "h" and found["lost"] in (37, 38) and found["longest_ms"] == 100 and found["app"] == "A"
    assert m.verdict(30, "a") and not m.verdict(90, "a") and not m.proved("a")
    for i in range(8):
        m.add(100 + i, "a", "A", play("66566656" * 4), {})
    assert m.proved("a") and m.take() > 60 and m.take() is None


def test_from_a_stutter_to_a_case_and_back(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 5)
    d.open = {}
    key = next(g["key"] for g in d.now["groups"] if g["name"] == "brave")
    now = lambda: __import__("time").monotonic()

    def rough():
        for _ in range(3):
            f = d.smooth.add(now(), key, "brave", play("6660066006600666" * 2, CPU), {key: 1})
        d.rough.append(f)
    rough()
    inc = d.measure(5.0)
    assert [i["rule"] for i in inc] == ["smooth"] and inc[0]["culprit"]["name"] == "brave" and not d.rough
    assert "processor has too much to do" in inc[0]["note"]
    asyncio.run(d.file(inc[0]))
    r = d.store().read(1)
    assert r["title"] == "Scrolling stutters in brave" and r["value"] in (37, 38) and r["seismograph"][-1]["fps"] < 80 and r["seismograph"][0]["fps"] is None
    assert "% of the motion lost, 1" in r["prompt"] and r["unit"] == "% lost" and "FPS while scrolling" in open(tmp_path / "reports/report-001.md").read()
    rough()
    assert d.measure(999.0) == [] or "smooth" not in [i["rule"] for i in d.measure(1000.0)]  # one open case is enough
    with pytest.raises(ValueError, match="still there"):
        asyncio.run(d.answer("close_case", {"case": 1}))
    asyncio.run(d.settle(2000.0)), asyncio.run(d.settle(9000.0))
    assert not d.store().done(1)  # nobody scrolled there since
    for _ in range(8):
        d.smooth.add(now(), key, "brave", play("66566656" * 4), {})
    asyncio.run(d.settle(10000.0)), asyncio.run(d.settle(12000.0))
    assert d.store().done(1)["note"] == "It went away by itself."


def test_it_learns_that_a_finger_moves_but_not_where(tmp_path):
    asked = []
    r, w = os.pipe()
    os.set_blocking(r, False)
    t = smooth.Touch.__new__(smooth.Touch)
    t.fd, t.down = r, False
    ev = lambda *e: os.write(w, struct.pack("qqHHi", 0, 0, *e))
    ev(3, 0x35, 777), ev(3, 0x36, 999), ev(1, 0x14A, 1), ev(0, 0, 0), ev(3, 0x36, 1000)
    assert t.read() == 3 and t.down and "777" not in json.dumps({k: str(v) for k, v in vars(t).items()})
    ev(1, 0x14A, 0)
    assert t.read() == 0 and not t.down
    t._only = lambda *a: asked.append(a)
    assert smooth.Touch.MOVES == (0x35, 0x36)


def test_the_eye_measures_waiting_and_work(phone, tmp_path):
    d = daemon(phone, tmp_path)
    fill(d, phone, 3)
    p = next(p for p in d.procs.table.values() if p.name == "brave")
    eye = smooth.Eye(phone.fs, d.soc.crtc, d.procs, {p: "b"})
    phone.psi(totals=(5_000_000, 0, 0))
    eye.look(.05)
    phone.psi(totals=(5_030_000, 0, 20_000))
    phone.soc(frames=6, refresh=120)
    frames, load = eye.look(.10)
    assert frames == 6 and load["cpu"] == pytest.approx(.03) and load["io"] == pytest.approx(.02) and load["app"] == 0 and load["span"] == pytest.approx(.05)
    phone.soc(frames=12, refresh=120)
    assert eye.look(.15) == (6, None)  # all is well: no need to know who works
    phone.put("/sys/kernel/debug/dri/ae01000.display-controller/crtc-0/status", "crtc:67\n")  # no refresh since the last look
    frames, load = eye.look(.20)
    assert frames == 0 and load["span"] == pytest.approx(.10)


def test_a_counter_that_is_late_is_no_hole():
    s = play("666")
    s.step(.05, 0, 6, True, CPU), s.step(.05, 12, 6, True, CPU)
    play("666", CPU, s=s)
    assert s.lost == 0 and s.time == pytest.approx(.4) and s.frames == 48


def test_finds_the_touchscreen_only(phone):
    for i, (n, prop) in enumerate((("pmic_pwrkey", 0), ("focaltech_ts", 2), ("gpio-keys", 0))):
        phone.put(f"/sys/class/input/event{i}/device/name", n + "\n"), phone.put(f"/sys/class/input/event{i}/device/properties", f"{prop}\n")
    assert smooth.touchscreen(phone.fs) == "/dev/input/event1"
