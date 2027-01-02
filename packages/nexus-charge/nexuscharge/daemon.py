# SPDX-License-Identifier: MIT
"""nexus-charged: runs while the phone is on the cable. Reads the battery, asks decide.py and sets the goal of the charger."""
import copy
import errno
import fcntl
import glob
import json
import os
import select
import signal
import socket
import struct
import sys
import time

from . import decide

OWNER = 1000
TICK = 60        # seconds between looks; they stand still while the phone sleeps, so they never wake it
CALM = 20        # the battery driver may report more often than it is worth a look
LINGER = 5       # seconds to stay after the cable is gone: a bad contact is not an unplugging
REALTIME_ALARM = 8  # CLOCK_REALTIME_ALARM from linux/time.h: wakes the phone


class Phone:
    """The battery and the chargers in /sys. The two thresholds are all it ever writes."""

    def __init__(self, root=""):
        self.root = root

    def text(self, path):
        try:
            with open(path) as f:
                return f.read().strip()
        except OSError:  # missing, or the charging firmware is not up
            return None

    def num(self, path):
        try:
            return int(self.text(path))
        except (TypeError, ValueError):
            return None

    def read(self):
        """What decide() wants to know, or None while the battery does not answer."""
        self.battery, online = None, []
        for d in glob.glob(self.root + "/sys/class/power_supply/*"):
            if self.text(d + "/type") != "Battery":
                online.append(self.num(d + "/online"))
            elif os.path.exists(d + "/charge_control_end_threshold"):
                self.battery = d
        if not self.battery:
            return None
        get = lambda name: self.num(f"{self.battery}/{name}")
        status, percent, temp = self.text(self.battery + "/status"), get("capacity"), get("temp")
        if percent is None or not 0 <= percent <= 100 or 1 not in online and 0 not in online:
            return None
        return {"percent": percent, "status": status or "Unknown", "ua": get("current_now"), "cycle": get("cycle_count"),
                "temp": None if temp is None else temp / 10, "plugged": any(o == 1 for o in online)}

    def set_goal(self, goal):
        """Charge to goal, and start again 5% lower.

        The driver always sends both numbers, one of them from memory, and that memory follows whatever the firmware
        last said. So the end comes first and last: whatever it remembered, the last request has the right end.
        """
        goal = min(100, max(decide.MIN, goal // 5 * 5))
        try:
            for name, n in ("end", goal), ("start", goal - 5), ("end", goal):
                with open(f"{self.battery}/charge_control_{name}_threshold", "w") as f:
                    f.write(str(n))
            return True
        except OSError:
            return False


def put(path, data, mode=0o644):
    """Replaces a file in one step."""
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w") as f:
        json.dump(data, f)
    os.replace(path + ".new", path)


def load(path):
    try:
        with open(path) as f:
            d = json.loads(f.read(65536))
        return d if type(d) is dict else {}
    except (OSError, ValueError):
        return {}


class Daemon:
    def __init__(self, root=""):
        self.phone, self.root = Phone(root), root
        self.saved, self.state = root + "/var/lib/nexus-charge/saved.json", root + "/run/nexus-charge/state.json"
        self.alarms = root + "/run/nexus-alarm"
        saved = load(self.saved)
        self.mem = decide.remembered(saved)
        # Another kernel may treat the charger differently.
        self.kernel = os.uname().version
        if saved.get("kernel") != self.kernel:
            self.mem["obeys"] = self.mem["resumes"] = None
        self.kept = self.shown = self.wake = None
        self.start = (self.phone.text("/proc/sys/kernel/random/boot_id") or "")[:8]

    def look(self, wall=None, boot=None, final=False):
        """One look at the battery. Returns whether the cable is in, None if nobody knows."""
        time.tzset()
        bat = self.phone.read()
        if bat is None:
            self.mem["goal"] = None  # the firmware forgets it when it restarts
            return None
        t = decide.Time(time.time() if wall is None else wall, time.clock_gettime(time.CLOCK_BOOTTIME) if boot is None else boot, self.start)
        alarm = load(self.alarms + "/next.json").get("alarm")
        self.mem, out = decide.decide(t, bat, alarm if decide.number(alarm) else None, self.mem)
        self.wake = out.pop("wake")
        # A wobbly cable must not change the goal: this charger may not start again after it.
        if (bat["plugged"] or final) and out["goal"] != self.mem["goal"]:
            self.mem["goal"] = out["goal"] if self.phone.set_goal(out["goal"]) else None
        keep = {k: self.mem[k] for k in decide.SAVED} | {"kernel": self.kernel}
        if keep != self.kept:
            try:
                put(self.saved, keep, 0o600)
                self.kept = copy.deepcopy(keep)
            except OSError:  # storage full: charging goes on, and the next look tries again
                pass
        if out != self.shown:
            put(self.state, out)
            self.shown = out
        return bat["plugged"]

    def answer(self, s):
        """One order from the socket."""
        c, _ = s.accept()
        with c:
            c.settimeout(1)
            uid = struct.unpack("3i", c.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
            try:
                if uid not in (0, OWNER):
                    c.sendall(b"error Only the owner of the phone may do this.\n")
                    return
                words, plugged = c.recv(64).decode("ascii", "replace").split(), self.look()
                wrong = decide.order(self.mem, words, plugged)
                if not wrong:
                    self.look()
                c.sendall((f"error {wrong}\n" if wrong else f"ok {(self.shown or {}).get('text') or 'Saved.'}\n").encode())
            except OSError:
                pass

    def listen_alarms(self):
        """A signal when next.json changes. Without the alarm package: when its folder appears."""
        for d in self.alarms, os.path.dirname(self.alarms):
            try:
                fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
            except OSError:
                continue
            fcntl.fcntl(fd, fcntl.F_NOTIFY, fcntl.DN_CREATE | fcntl.DN_RENAME | fcntl.DN_DELETE | fcntl.DN_MODIFY)
            return fd

    def run(self):
        orders = socket.socket(fileno=3)
        news = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK, 15)  # NETLINK_KOBJECT_UEVENT
        news.bind((0, 1))
        flags = os.TFD_NONBLOCK | os.TFD_CLOEXEC
        try:
            timer = os.timerfd_create(REALTIME_ALARM, flags=flags)
        except OSError:  # not allowed to wake the phone
            timer = os.timerfd_create(time.CLOCK_REALTIME, flags=flags)
        bell, ring = socket.socketpair()
        bell.setblocking(False), ring.setblocking(False)
        signal.signal(signal.SIGIO, lambda *_: None)
        signal.set_wakeup_fd(ring.fileno(), warn_on_full_buffer=False)
        folder = None
        p = select.poll()
        for fd in orders.fileno(), news.fileno(), timer, bell.fileno():
            p.register(fd, select.POLLIN)

        born = last = time.monotonic()
        while True:
            if folder is not None:
                os.close(folder)
            folder = self.listen_alarms()  # before the look, so that no change is missed
            plugged = self.look()
            looked = time.monotonic()
            if plugged is not False:
                last = looked
            elif looked - last >= LINGER and self.look(final=True) is False:
                # Plugged in from now on, systemd starts it again.
                os._exit(0)
            # An absolute time, and the clock being set also ends the wait.
            try:
                os.timerfd_settime(timer, flags=os.TFD_TIMER_ABSTIME | os.TFD_TIMER_CANCEL_ON_SET, initial=self.wake or 0)
            except OSError as e:
                if e.errno == errno.ECANCELED:  # set just now: look again
                    continue
            due = looked + (TICK if plugged or plugged is None and looked - born > 120 else LINGER)
            while (rest := due - time.monotonic()) > 0:
                ready = [fd for fd, _ in p.poll(rest * 1000 + 1)]
                if orders.fileno() in ready:
                    self.answer(orders)
                    last = time.monotonic()
                    break
                if timer in ready or bell.fileno() in ready:
                    drain(timer, bell)
                    break
                if news.fileno() in ready and (n := read_news(news)):
                    # A charger speaks up at once, the battery only now and then.
                    due = min(due, time.monotonic() if n == "charger" else looked + CALM)


def drain(timer, bell):
    for read in (lambda: os.read(timer, 8)), (lambda: bell.recv(4096)):
        try:
            read()
        except OSError:  # nothing there, or the clock was set
            pass


def read_news(s):
    """Empties the kernel's messages. 'charger', 'battery' or None."""
    found = None
    while True:
        try:
            m = s.recv(8192)
        except BlockingIOError:
            return found
        except OSError:  # too many at once, some are lost
            return "charger"
        if b"SUBSYSTEM=power_supply\0" in m:
            found = "charger" if b"POWER_SUPPLY_ONLINE=" in m else found or "battery"


def main():
    args = sys.argv[1:]
    if args == ["release"]:  # the package goes away, or the service broke: charge like any other phone
        phone = Phone()
        phone.read()
        sys.exit(0 if phone.battery and phone.set_goal(100) else 1)
    Daemon(args[1] if args[:1] == ["--root"] else "").run()
