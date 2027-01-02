# SPDX-License-Identifier: MIT
import json
import shutil

import pytest
from pretend import BAT, USB, at

from nexuscharge import decide
from test_night import nights


def test_numbers_for_the_driver(phone):
    """Whatever the driver remembers, the last request has the right end, and 5% lower it starts again."""
    for forgets in False, True:
        phone.forgets = forgets
        for goal in (80, 100, 80, 85, 90, 55, 60, 100, 55, 95):
            phone.d.phone.read()
            assert phone.d.phone.set_goal(goal)
            assert phone.fw[1] == goal and (forgets or phone.fw[0] == goal - 5), goal
    for asked, got in (200, 100), (-5, 55), (83, 80):
        phone.d.phone.set_goal(asked)
        assert phone.fw[1] == got


def test_holds_and_obeys(phone):
    phone.until("2027-03-03 00:30")
    phone.look()
    assert phone.goals == [80] and phone.state["obeys"] is True and phone.state["text"] == "Stops at 80%."
    assert len(phone.sent) == 3  # written once, not at every look


def test_deaf_charger(phone):
    phone.kind = "deaf"
    phone.until("2027-03-03 02:00")
    assert phone.percent > 90 and phone.state["obeys"] is False
    assert phone.state["text"] == "The charger does not obey: it should stop at 80% but goes on."
    phone.until("2027-03-03 06:00")
    assert phone.percent > 99 and phone.state["obeys"] is False  # full is not the same as held


def test_no_hasty_judgement(phone):
    phone.percent, phone.fw = 90.0, (95, 100)
    phone.look()
    assert phone.state["obeys"] is None
    phone.wall += 240
    phone.boot += 240
    phone.look()
    assert phone.state["obeys"] is None


def test_charger_that_starts_only_once(phone):
    """As seen on this phone once: after a stop only a replug helps."""
    phone.kind = "latch"
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 06:00", asleep=False)
    assert phone.state["goal"] == 100 and phone.percent < 81
    assert phone.state["text"] == "Charging does not start again by itself. Unplug the cable and plug it in once."
    assert phone.state["full_at"] is None and phone.d.mem["resumes"] is False
    phone.unplugged(1)
    phone.until("2027-03-03 06:30", asleep=False)
    assert phone.percent > 83 and phone.state["why"] == "alarm"
    # The next night it does not promise what cannot be.
    phone.unplugged(15 * 60, drain=40)
    phone.alarm("2027-03-04 07:00")
    phone.until("2027-03-04 06:00")
    assert phone.state["goal"] == 80 and phone.d.wake is None and phone.state["full_at"] is None
    assert "only after the cable was out" in phone.state["text"]
    # But plugged in late and empty it just charges.
    phone.unplugged(1, drain=0), phone.unplugged(21 * 60, drain=60)
    phone.alarm("2027-03-05 05:00")
    phone.look()
    assert phone.state["goal"] == 100 and phone.state["why"] == "alarm"
    # A new kernel gets a new chance.
    f = phone.root / "var/lib/nexus-charge/saved.json"
    f.write_text(json.dumps(json.loads(f.read_text()) | {"kernel": "#1 old"}))
    phone.restart()
    assert phone.d.mem["resumes"] is None and phone.d.mem["obeys"] is None


def test_now_after_a_hold_with_such_a_charger(phone):
    """The replug it asks for must not end the order."""
    phone.kind = "latch"
    phone.until("2027-03-03 00:30")
    phone.order("now")
    phone.until("2027-03-03 00:50", asleep=False)
    assert "Unplug the cable" in phone.state["text"]
    phone.unplugged(1)
    phone.until("2027-03-03 01:30")
    assert phone.state["why"] == "now" and phone.percent > 85


def test_monthly_with_such_a_charger(phone):
    """It may not stop on the way, so it goes straight to 100%, in the evening."""
    phone.kind = "latch"
    phone.look()
    phone.d.mem.update(resumes=False, full=[round(at("2027-01-01 10:00")), 20])
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 03:00")
    assert phone.goals == [80, 100, 80] and phone.percent > 99 and phone.d.mem["resumes"] is False


def test_first_moment_on_the_cable_teaches_nothing(phone):
    phone.percent, phone.running = 78.0, False
    phone.look()
    phone.boot += 20
    phone.wall += 20
    phone.look()
    phone.running = True
    for _ in range(8):
        phone.percent = 78
        phone.look()
        phone.boot += 60
        phone.wall += 60
    assert phone.d.mem["resumes"] is None and phone.d.mem["stopped"] is False


def test_resumes_is_learned(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 06:30")
    assert phone.d.mem["resumes"] is True


def test_now(phone):
    phone.order("now")
    assert phone.state["goal"] == 100 and phone.state["why"] == "now" and phone.state["full_at"]
    phone.order("now", "off")
    assert phone.state["goal"] == 80
    phone.order("now")
    phone.until("2027-03-03 03:00")
    assert phone.percent > 99 and phone.state["text"] == "Full." and phone.state["full_at"] is None
    phone.unplugged(30, drain=10)
    phone.look()
    assert phone.state["goal"] == 80 and phone.d.mem["now"] is None


def test_now_while_unplugged(phone):
    phone.look()
    phone.cable(False)
    phone.look(), phone.order("now")
    assert phone.state["text"] == "Charges to 100% next time."
    phone.wall += 9000
    phone.boot += 9000
    phone.cable(True)
    phone.look()
    assert phone.state["why"] == "now"
    phone.unplugged(30)
    phone.look()
    assert phone.state["why"] == "limit"


def test_limit(phone):
    for n in ("80", "85", "90", "95", "100"):
        assert phone.order("limit", n) is None and phone.fw == (int(n) - 5, int(n)) and phone.state["limit"] == int(n)
    assert phone.state["why"] == "off" and phone.state["text"].startswith("Charges to 100%.")
    for bad in (["limit", "75"], ["limit", "83"], ["limit", "100\n"], ["limit"], ["limit", "٨٠"], ["auto"], ["auto", "1"], ["now", "on"], [], ["rm", "-rf"]):
        assert phone.order(*bad)
    assert phone.state["limit"] == 100
    phone.restart()
    phone.look()
    assert phone.state["limit"] == 100


def test_hot(phone):
    phone.percent = 63.0
    phone.look()
    phone.temp = 42.5
    phone.look()
    assert phone.state["why"] == "hot" and phone.state["goal"] == 60
    phone.minute(), phone.look()
    for t in (41.9, 40.0, 42.2, 38.5):  # not up and down
        phone.temp = t
        phone.percent -= 1.2
        phone.look()
        assert phone.state["why"] == "hot"
    phone.percent = 60.5  # the percentage wobbles too
    phone.look()
    assert phone.goals == [80, 60, 55]
    phone.temp = 37.9
    phone.look()
    assert phone.goals == [80, 60, 55, 80] and phone.state["why"] == "limit"


def test_hot_and_nearly_empty(phone):
    phone.percent, phone.temp = 30.0, 45.0
    phone.look()
    assert phone.fw == (50, 55) and "to 55% only" in phone.state["text"]


def test_hot_during_the_last_charge(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 04:40")
    phone.temp = 43
    phone.until("2027-03-03 04:50")
    assert phone.state["why"] == "hot" and phone.state["goal"] <= phone.percent
    phone.temp = 36
    phone.until("2027-03-03 06:58")
    assert phone.state["why"] == "alarm" and phone.percent > 99


def test_hot_never_strands_a_charger_that_starts_once(phone):
    phone.d.mem["resumes"] = False
    phone.temp = 45
    phone.look()
    assert phone.state["goal"] == 80


@pytest.mark.parametrize("due", ["days", "cycles"])
def test_full_charge_now_and_then(phone, due):
    phone.wall = at("2027-03-02 10:00")
    phone.look()
    if due == "days":
        phone.d.mem["full"] = [round(at("2027-01-28 10:00")), 39]
    else:
        phone.cycle += 10
    phone.until("2027-03-02 20:00")
    assert phone.goals == [80]  # never by day
    phone.until("2027-03-03 06:05")
    assert phone.goals[:2] == [80, 100] and phone.percent > 99 and phone.first(100) < "05:00"
    assert phone.d.mem["full"] == [pytest.approx(phone.wall, abs=7200), phone.cycle]
    phone.unplugged(16 * 60, drain=40)
    phone.goals.clear()
    phone.until("2027-03-04 06:00")
    assert phone.goals == [80]


def test_full_charge_waits_for_a_night(phone):
    phone.wall = at("2027-03-02 10:00")
    phone.look()
    phone.d.mem["full"] = [round(at("2027-01-01 10:00")), 20]
    phone.until("2027-03-02 18:00")
    assert phone.goals == [80] and phone.d.wake > at("2027-03-02 21:00")


def test_alarm_nights_count_as_full(phone):
    phone.look()
    phone.d.mem["full"] = [round(at("2027-01-28 10:00")), 39]
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 07:00")
    assert phone.state["why"] == "alarm" and phone.d.mem["full"][0] > at("2027-03-03 04:00")


def test_missing_files(phone):
    for name in ("current_now", "temp", "cycle_count", "status"):
        (phone.root / BAT / name).unlink()
        assert phone.d.look(wall=phone.wall, boot=phone.boot) is True
    assert phone.state["goal"] == 80
    (phone.root / BAT / "capacity").unlink()
    assert phone.d.look(wall=phone.wall, boot=phone.boot) is None
    phone.look()
    assert len(phone.sent) == 6  # the firmware was away: told again
    shutil.rmtree(phone.root / USB)
    (phone.root / USB).mkdir()
    (phone.root / USB / "type").write_text("USB")
    assert phone.d.look(wall=phone.wall, boot=phone.boot) is False
    shutil.rmtree(phone.root / BAT)
    assert phone.d.look(wall=phone.wall, boot=phone.boot) is None


@pytest.mark.parametrize("text", ["", "[]", "null", "{", '{"alarm": "x"}', '{"alarm": true}', '{"alarm": 1e999}', '{"alarm": -5}', '{"alarm": {}}'])
def test_bad_alarm_file(phone, text):
    (phone.root / "run/nexus-alarm/next.json").write_text(text)
    phone.look()
    assert phone.state["goal"] == 80 and phone.d.wake is None


def test_bad_saved_file(phone):
    f = phone.root / "var/lib/nexus-charge/saved.json"
    for text in ("", "[1]", '{"limit": 55, "auto": 1, "stay": [1], "unplugs": [[1]], "full": 7, "bands": [], "fill": "x", "left": "y"}',
                 '{"bands": {"80": []}, "unplugs": 3, "stay": 9, "limit": true, "now": [], "fill": [1, 2]}'):
        f.write_text(text)
        phone.restart()
        phone.look()
        assert phone.state["goal"] == 80
    f.write_text('{"limit": 90, "unplugs": 3}')
    phone.restart()
    phone.look()
    assert phone.state["limit"] == 90


def test_state_has_the_agreed_keys(phone):
    phone.look()
    assert list(phone.state) == ["limit", "auto", "plugged", "percent", "goal", "why", "full_at", "obeys", "text"]


def test_decide_changes_nothing_it_was_given(phone):
    phone.look()
    nights(phone, ["07:10"] * 8)
    before = json.dumps(phone.d.mem)
    decide.decide(decide.Time(phone.wall, phone.boot + 4000, "x"), phone.d.phone.read(), None, phone.d.mem)
    assert json.dumps(phone.d.mem) == before
