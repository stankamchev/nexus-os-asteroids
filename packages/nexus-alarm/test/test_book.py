import json
import time

import pytest
from conftest import Phone, unix, zone

from nexusalarm import book
from nexusalarm.book import Refused


def test_once(phone):
    a = phone.book.add("7:00", name="Work")
    assert phone.book.next() == {"alarm": unix("2027-01-05 07:00"), "any": unix("2027-01-05 07:00")}
    assert phone.answered("2027-01-08 00:00") == ["01-05 07:00"]
    assert phone.book.shown(a) == {"id": 1, "kind": "alarm", "time": "07:00", "days": [], "date": None, "name": "Work", "on": False, "next": None}


def test_ringing_says_what(phone):
    phone.book.add("07:00", name="Work")
    phone.clock.to("2027-01-05 07:00")
    assert phone.look() == {"id": 1, "kind": "alarm", "name": "Work", "at": unix("2027-01-05 07:00")}


def test_weekdays(phone):
    phone.book.add("07:00", days=["fri", "mon"])
    assert phone.book.items[0]["days"] == ["mon", "fri"]
    assert phone.answered("2027-01-16 00:00") == ["01-08 07:00", "01-11 07:00", "01-15 07:00"]


def test_same_weekday_later_and_earlier(phone):
    phone.book.add("22:30", days=["mon"])
    phone.book.add("21:30", days=["mon"])
    assert phone.answered("2027-01-12 00:00") == ["01-04 22:30", "01-11 21:30", "01-11 22:30"]


def test_date(phone):
    phone.book.add("09:15", date="2027-02-01")
    assert phone.answered("2027-03-01 00:00") == ["02-01 09:15"]
    with pytest.raises(Refused):
        phone.book.add("09:15", date="2027-02-01")


def test_summer_time_begins(tmp_path):
    """28 March 2027: 03:00 becomes 04:00. 07:00 stays 07:00, and 03:30 does not exist."""
    p = Phone(tmp_path, "2027-03-26 12:00")
    p.book.add("07:00", days=book.DAYS)
    p.book.add("03:30", days=book.DAYS)
    assert p.answered("2027-03-29 12:00") == ["03-27 03:30", "03-27 07:00", "03-28 04:30", "03-28 07:00", "03-29 03:30", "03-29 07:00"]


def test_summer_time_ends(tmp_path):
    """31 October 2027: 04:00 becomes 03:00, so 03:30 comes twice and rings once."""
    p = Phone(tmp_path, "2027-10-30 12:00")
    p.book.add("07:00", days=book.DAYS)
    p.book.add("03:30", days=book.DAYS)
    assert p.answered("2027-11-01 12:00") == ["10-31 03:30", "10-31 07:00", "11-01 03:30", "11-01 07:00"]


def test_time_zone(phone):
    phone.book.add("07:00", days=book.DAYS)
    zone("America/New_York")
    assert time.strftime("%H:%M", time.localtime(phone.book.next()["alarm"])) == "07:00"


def test_timer_ignores_the_clock(phone):
    phone.book.timer(300, "Tea")
    phone.clock.t += 7200  # the network sets the clock
    assert not phone.look()
    assert phone.book.next()["any"] == phone.clock.t + 300
    phone.clock.go(300)
    assert phone.look()["name"] == "Tea"
    phone.book.stop()
    assert phone.book.items == []


def test_timer_survives_a_restart(phone):
    phone.book.timer(600)
    phone.book.save()
    phone.clock.go(60)
    phone.reboot()
    assert phone.book.next() == {"alarm": None, "any": phone.clock.t + 540}


def test_small_step_back_does_not_ring_twice(phone):
    phone.book.add("07:00", days=book.DAYS)
    phone.clock.to("2027-01-05 07:00")
    assert phone.look()
    phone.book.stop()
    phone.clock.t -= 20
    assert phone.answered("2027-01-05 12:00") == []
    assert phone.book.next()["alarm"] == unix("2027-01-06 07:00")


def test_clock_far_ahead_and_back(phone):
    phone.book.add("07:00", days=book.DAYS)
    good = phone.clock.t
    phone.clock.t += 400 * 86400
    phone.look()
    phone.clock.t = good
    phone.look()
    assert phone.answered("2027-01-05 12:00") == ["01-05 07:00"]


def test_clock_not_set_yet(phone):
    phone.book.add("07:00", days=book.DAYS)
    phone.book.save()
    good = phone.clock.t
    phone.clock.t = 5000
    phone.reboot()
    assert phone.book.next() == {"alarm": None, "any": None} and not phone.book.notices
    assert phone.book.shown(phone.book.items[0])["next"] is None
    with pytest.raises(Refused):
        phone.book.add("08:00")
    phone.clock.t = good + 300
    assert not phone.look() and not phone.book.notices  # nothing was missed since 1970
    phone.clock.t = good + 9 * 3600 + 120  # 07:02 by now
    assert phone.look()


@pytest.mark.parametrize("minutes, rings", [(0, True), (9, True), (11, False), (3000, False)])
def test_off_at_that_time(phone, minutes, rings):
    phone.book.add("07:00", name="Work")
    phone.book.add("07:00", days=["tue"])
    phone.book.save()
    phone.clock.to("2027-01-05 07:00")
    phone.reboot(minutes * 60)
    assert bool(phone.book.ringing()) is rings
    day = "2027-01-05 " if minutes > 1440 else ""
    assert phone.book.notices == ([] if rings else [f"Missed alarm, {day}07:00: Work", f"Missed alarm, {day}07:00"])
    assert [i["on"] for i in phone.book.items] == [False, True]


def test_off_for_weeks_tells_once(phone):
    phone.book.add("07:00", days=book.DAYS)
    phone.book.save()
    phone.clock.to("2027-03-01 12:00")
    phone.reboot()
    assert phone.book.notices == ["Missed alarm, 07:00"] and not phone.book.ringing()


def test_old_one_time_alarm_does_not_ring_today(phone):
    phone.book.add("07:00")
    phone.book.save()
    phone.clock.to("2027-01-06 07:03")
    phone.reboot()
    assert not phone.book.ringing() and phone.book.notices == ["Missed alarm, 2027-01-05 07:00"]


def test_restart_while_ringing(phone):
    phone.book.add("07:00")
    phone.clock.to("2027-01-05 07:00")
    phone.look()
    phone.reboot(60)
    assert phone.book.ringing()["id"] == 1
    phone.reboot(3 * 3600)
    assert not phone.book.ringing() and phone.book.notices


def test_restart_while_snoozing(phone):
    phone.book.add("07:00")
    phone.clock.to("2027-01-05 07:00")
    phone.look()
    phone.book.snooze(5)
    phone.book.save()
    phone.reboot(60)
    assert phone.book.next()["alarm"] == unix("2027-01-05 07:05")
    assert phone.to("2027-01-05 07:06") == ["01-05 07:05"]


def test_two_at_the_same_minute(phone):
    phone.book.add("07:00", name="Work")
    phone.book.add("07:00", days=["tue"], name="Medicine")
    phone.clock.to("2027-01-05 07:00")
    assert phone.look()["name"] == "Work, Medicine"
    phone.book.snooze()
    assert not phone.book.ringing() and phone.book.next()["alarm"] == unix("2027-01-05 07:10")
    phone.clock.go(600)
    assert phone.look() == {"id": 1, "kind": "alarm", "name": "Work, Medicine", "at": unix("2027-01-05 07:10")}
    phone.book.stop()
    assert not phone.look()
    assert phone.book.next()["alarm"] == unix("2027-01-12 07:00")


def test_nobody_answers(phone):
    """10 minutes, three times again, then quiet: never for ever."""
    phone.book.add("07:00")
    assert phone.to("2027-01-05 12:00") == ["01-05 07:00", "01-05 07:20", "01-05 07:40", "01-05 08:00"]
    assert phone.book.notices == ["Missed alarm, 07:00"] and phone.book.next()["any"] is None


def test_snooze_begins_the_count_again(phone):
    phone.book.add("07:00")
    phone.clock.to("2027-01-05 07:00")
    phone.look()
    assert phone.to("2027-01-05 07:45") == ["01-05 07:20", "01-05 07:40"]
    phone.book.snooze(9)
    assert len(phone.to("2027-01-05 12:00")) == 4


def test_snoozed_one_can_be_stopped_and_switched_off(phone):
    for how in ("stop", "off"):
        a = phone.book.add("07:00", days=book.DAYS)
        phone.clock.to("2027-01-05 07:00" if how == "stop" else "2027-01-06 07:00")
        phone.look()
        phone.book.snooze()
        phone.book.stop() if how == "stop" else phone.book.switch(a["id"], False)
        phone.clock.go(700)
        assert not phone.look()


def test_switch_on_again(phone):
    a = phone.book.add("07:00")
    phone.answered("2027-01-05 08:00")
    assert phone.book.next()["any"] is None
    phone.book.switch(a["id"], True)
    assert phone.book.next()["any"] == unix("2027-01-06 07:00")
    assert phone.book.add("7:00")["id"] == a["id"] and len(phone.book.items) == 1


def test_reminder(phone):
    phone.book.remind("Call the doctor", "2027-01-05 10:00")
    assert phone.book.next() == {"alarm": None, "any": unix("2027-01-05 10:00")}
    assert phone.to("2027-01-05 10:00") == ["01-05 10:00"]
    assert phone.book.ringing()["kind"] == "reminder"
    phone.to("2027-01-05 12:00")
    assert phone.book.notices == ["Reminder, 10:00: Call the doctor"] and phone.book.items == []


@pytest.mark.parametrize("order", [
    lambda b: b.add("24:00"), lambda b: b.add("7"), lambda b: b.add("07:60"), lambda b: b.add("07:00\n"), lambda b: b.add("٠٧:٠٠"),
    lambda b: b.add("07:00", days=["today"]), lambda b: b.add("07:00", days=["mon"], date="2027-02-01"), lambda b: b.add("07:00", date="1.2.2027"),
    lambda b: b.timer(0), lambda b: b.timer(True), lambda b: b.timer(10 ** 9), lambda b: b.timer("5"), lambda b: b.remind("", "2027-02-01 10:00"),
    lambda b: b.remind("x", "2026-02-01 10:00"), lambda b: b.remind("x", "10:00"), lambda b: b.remove(9), lambda b: b.stop(), lambda b: b.snooze()])
def test_refused(phone, order):
    with pytest.raises(Refused):
        order(phone.book)
    assert phone.book.items == []


def test_damaged_file(phone, tmp_path):
    (tmp_path / "state.json").write_text('{"items": [')
    phone.reboot()
    assert phone.book.notices and (tmp_path / "state.json.bad").exists()
    phone.book.add("07:00")
    phone.book.save()
    assert json.loads((tmp_path / "state.json").read_text())["items"]


def test_full_storage_still_rings(phone, monkeypatch):
    phone.book.add("07:00")
    def full():
        raise OSError(28, "No space left")
    monkeypatch.setattr(phone.book, "save", full)
    phone.clock.to("2027-01-05 07:00")
    assert phone.look()


def test_names_are_one_line(phone):
    assert phone.book.add("07:00", name="a\nb\x1b[31m" + "x" * 500)["name"].startswith("a b [31mxxx")
    assert len(phone.book.items[0]["name"]) == 200
