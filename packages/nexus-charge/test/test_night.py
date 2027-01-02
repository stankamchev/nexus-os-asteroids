# SPDX-License-Identifier: MIT
import json

import pytest
from pretend import at


@pytest.mark.parametrize("hours", [0.7, 1.3, 2.4])
def test_full_for_the_alarm(phone, hours):
    phone.hours = hours
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 02:00")
    assert 79 <= phone.percent <= 81 and phone.state["goal"] == 80 and phone.state["why"] == "limit"
    assert phone.state["text"] == "Stops at 80%. Full by 06:30." and phone.state["full_at"] == at("2027-03-03 06:30")
    phone.until("2027-03-03 06:58")
    assert phone.percent > 99 and phone.state["why"] == "alarm" and phone.goals == [80, 100]
    assert phone.first(100) > "03:30"
    # It stays full while the owner gets up, and the limit is back for the day.
    phone.alarm("2027-03-04 07:00")
    phone.until("2027-03-03 07:50", asleep=False)
    assert phone.goals == [80, 100]
    phone.cable(False), phone.look(), phone.look(final=True)
    assert phone.fw == (75, 80) and phone.state["plugged"] is False and phone.state["text"] == "Charges to 80% next time."


def test_learns_the_speed(phone):
    """After one night with a fast charger it starts later the next night."""
    phone.hours = 0.7
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 07:30")
    first = phone.first(100)
    assert set(phone.d.mem["bands"]) >= {"80", "85", "90", "95"}
    phone.unplugged(15 * 60, drain=55)
    phone.log.clear()
    phone.alarm("2027-03-04 07:00")
    phone.until("2027-03-04 06:50")
    assert phone.first(100) > first and phone.percent > 99


def test_plugged_in_early_sleeps_through_the_evening(phone):
    """The wake-up is set although it is not night yet when the phone falls asleep."""
    phone.wall = at("2027-03-02 16:00")
    phone.percent = 79.5
    phone.alarm("2027-03-03 07:00")
    phone.look()
    assert at("2027-03-03 03:00") < phone.d.wake < at("2027-03-03 05:00")


def test_late_and_empty_charges_at_once(phone):
    phone.wall, phone.percent = at("2027-03-03 03:30"), 20
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 07:00")
    assert phone.goals == [100]


def test_alarm_moved(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 01:00")
    early = phone.d.wake
    phone.alarm("2027-03-03 05:00")
    phone.look()
    assert phone.d.wake == early - 7200
    phone.alarm("2027-03-03 09:00")
    phone.until("2027-03-03 05:30")
    assert phone.goals == [80] and phone.percent < 81
    phone.until("2027-03-03 08:59")
    assert phone.goals == [80, 100] and phone.percent > 99


def test_alarm_moved_while_it_fills(phone):
    phone.hours = 2.4
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 04:40")
    assert phone.state["goal"] == 100
    phone.alarm("2027-03-03 07:20")  # a little: goes on without a stop
    phone.until("2027-03-03 05:00")
    assert phone.goals == [80, 100] and phone.state["full_at"] >= at("2027-03-03 06:50")
    phone.alarm("2027-03-03 11:30")  # much: waits again
    phone.look()
    assert phone.goals == [80, 100, 80] and phone.d.wake > at("2027-03-03 08:00")


@pytest.mark.parametrize("when", ["02:00", "04:40"])
def test_alarm_deleted(phone, when):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 " + when)
    phone.alarm(None)
    phone.look()
    assert phone.state["goal"] == 80 and phone.state["full_at"] is None and phone.d.wake is None
    (phone.root / "run/nexus-alarm/next.json").unlink()
    phone.until("2027-03-03 07:00")
    assert phone.state["goal"] == 80 and phone.percent < 95


def test_out_and_in_at_three(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 03:00")
    phone.unplugged(10, drain=2)
    phone.until("2027-03-03 03:30")
    assert phone.state["goal"] == 80 and phone.d.wake
    phone.until("2027-03-03 06:58")
    assert phone.percent > 99 and phone.state["why"] == "alarm"


def test_nap_and_day_hold_at_the_limit(phone):
    phone.wall, phone.percent = at("2027-03-02 12:00"), 70
    phone.alarm("2027-03-02 15:00")
    phone.until("2027-03-02 17:00")
    assert phone.goals == [80]


def test_auto_off(phone):
    phone.alarm("2027-03-03 07:00")
    assert phone.order("auto", "off") is None
    phone.until("2027-03-03 07:00")
    assert phone.goals == [80] and phone.state["auto"] is False


def nights(phone, times, year="2027-02-"):
    phone.d.mem["unplugs"] = [[round(at(f"{year}{i + 15:02} {t}")), int(t[:2]) * 60 + int(t[3:])] for i, t in enumerate(times)]


def test_habit(phone):
    nights(phone, ["07:10", "07:30", "07:20", "07:25", "10:00", "07:05", "07:15"])
    phone.until("2027-03-03 02:00")
    assert phone.state["text"] == "Stops at 80%. Full by 06:50."
    phone.until("2027-03-03 07:30")
    assert phone.percent > 99 and phone.state["why"] == "habit" and phone.goals == [80, 100]


@pytest.mark.parametrize("times", [["07:10"] * 6, ["07:00", "09:00", "05:00", "11:00", "07:10", "08:00", "06:00"]])
def test_no_habit(phone, times):
    nights(phone, times)
    phone.until("2027-03-03 07:30")
    assert phone.goals == [80]


def test_alarm_before_habit(phone):
    nights(phone, ["07:10"] * 8)
    phone.alarm("2027-03-03 09:00")
    phone.until("2027-03-03 02:00")
    assert phone.state["full_at"] == at("2027-03-03 08:30")
    phone.alarm("2027-03-03 18:00")  # this one is not for getting up
    phone.look()
    assert phone.state["full_at"] == at("2027-03-03 06:40")


def test_habit_is_learned(phone):
    for day in range(3, 11):
        phone.until(f"2027-03-{day:02} 07:{day + 10}", asleep=True)
        phone.unplugged(3 * 60, drain=10)                      # a charge by day does not count
        phone.until(f"2027-03-{day:02} 11:30")
        phone.unplugged(11 * 60, drain=25)
    got = phone.d.mem["unplugs"]
    phone.look()
    got = phone.d.mem["unplugs"]
    assert [m for _, m in got] == [7 * 60 + d + 10 for d in range(3, 11)]
    assert phone.state["full_at"] == at("2027-03-11 06:50")


def test_wobbly_cable(phone):
    """Out for a second: nothing is written, so a charger that starts only once goes on."""
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 05:00")
    sent = len(phone.sent)
    phone.cable(False)
    assert phone.look() is False and phone.state["plugged"] is False
    phone.cable(True)
    phone.look()
    assert len(phone.sent) == sent and phone.state["why"] == "alarm"


def test_clock_changes(phone):
    # Summer time begins at 02:00 on this night.
    phone.wall = at("2027-03-27 23:00")
    phone.alarm("2027-03-28 07:00")
    phone.until("2027-03-28 06:58")
    assert phone.goals == [80, 100] and phone.percent > 99


def test_clock_not_set(phone):
    """The phone starts in 1970. Nothing is planned or remembered, and no time of plugging in is believed later."""
    real, phone.wall = phone.wall, 20000
    phone.alarm("2027-03-03 07:00")
    phone.look()
    assert phone.state["goal"] == 80 and phone.d.wake is None and phone.d.mem["full"] is None
    phone.wall = real
    phone.until("2027-03-03 06:58")
    assert phone.goals == [80, 100] and phone.percent > 99


def test_clock_jumps(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 01:00")
    phone.wall += 3 * 3600  # another time zone, or the network had the right time
    phone.look()
    assert phone.state["goal"] in (80, 100)
    phone.wall -= 6 * 3600
    phone.look()
    assert phone.state["goal"] == 80 and phone.d.wake > phone.wall


def test_restart_in_the_night(phone):
    phone.alarm("2027-03-03 07:00")
    phone.until("2027-03-03 05:00")
    phone.restart()
    phone.look()
    assert phone.state["why"] == "alarm" and phone.fw == (95, 100)
    saved = json.loads((phone.root / "var/lib/nexus-charge/saved.json").read_text())
    assert saved["fill"] == [at("2027-03-03 07:00"), "alarm"]
