import os
import sys
import time

import pytest

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
from nexusalarm.book import Book  # noqa: E402


class Fake:
    """A clock that the test moves. boot runs on while the time of day is set."""

    def __init__(self, at):
        self.t, self.b, self.id = at, 1000.0, "one"

    def now(self):
        return self.t

    def boot(self):
        return self.b

    def go(self, seconds):
        self.t += seconds
        self.b += seconds

    def to(self, text):
        self.go(unix(text) - self.t)

    def restart(self, off=0):
        self.t += off
        self.b, self.id = 5.0, self.id + "x"


def unix(text):
    return int(time.mktime(time.strptime(text, "%Y-%m-%d %H:%M"))) if len(text) == 16 else int(time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S")))


class Phone:
    def __init__(self, folder, at="2027-01-04 22:00"):  # a Monday
        self.folder, self.clock = str(folder), Fake(unix(at))
        self.book = Book(self.folder, self.clock)

    def reboot(self, off=0):
        """Nothing but the file survives."""
        self.clock.restart(off)
        self.book = Book(self.folder, self.clock)
        self.look()

    def look(self):
        self.book.look()
        return self.book.ringing()

    def to(self, text):
        """Go there, stopping wherever the wake-up timer would go off. Returns when it began to ring."""
        rang, end = [], unix(text)
        was = self.look()
        while (w := self.book.wake()) and w <= end:
            assert w > self.clock.t, "the timer would go off again and again"
            self.clock.go(w - self.clock.t)
            now = self.look()
            if now and (not was or now != was):
                rang.append(time.strftime("%m-%d %H:%M", time.localtime(self.clock.t)))
            was = now
        self.clock.go(end - self.clock.t)
        self.look()
        return rang

    def answered(self, text):
        """The same, and somebody stops it each time."""
        rang, end = [], unix(text)
        while (w := self.book.wake()) and w <= end:
            self.clock.go(w - self.clock.t)
            if self.look():
                rang.append(time.strftime("%m-%d %H:%M", time.localtime(self.clock.t)))
                self.book.stop()
        self.clock.go(end - self.clock.t)
        return rang


def zone(name):
    os.environ["TZ"] = name
    time.tzset()


@pytest.fixture(autouse=True)
def sofia():
    old = os.environ.get("TZ")
    zone("Europe/Sofia")
    yield
    os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
    time.tzset()


@pytest.fixture
def phone(tmp_path):
    return Phone(tmp_path)
