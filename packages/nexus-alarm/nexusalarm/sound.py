# SPDX-License-Identifier: MIT
"""Makes the noise: from quiet to loud through the phone's own speaker, until told to stop.

Everything here may fail, as when the user's session is not there yet after a restart. Then the next way is tried,
again and again."""
import array
import json
import os
import pwd
import select
import subprocess
import threading
import time

from . import SHARE, STATE
from .book import log

RATE, CHUNK = 48000, 24000  # half a second at a time, so that loudness and calls are followed
RISE = 60                   # seconds until it is as loud as it gets
QUIET, CALL = 0.05, 0.06    # where it starts, and how loud it is during a call
BARE = 0.4                  # at most, straight to the chip: nobody has set its volume, and the speaker must not suffer
SAVED = STATE + "/volume.json"  # survives a restart in the middle of an alarm


class User:
    """The phone's owner. Sound, vibration and notifications live in the owner's session."""

    def __init__(self, uid):
        self.uid, self.run = uid, os.environ.get("NEXUS_ALARM_SESSION", f"/run/user/{uid}")

    def args(self):
        try:
            p = pwd.getpwuid(self.uid)
        except KeyError:
            raise OSError(f"no user {self.uid}") from None
        env = {"PATH": os.environ.get("PATH", "/usr/bin"), "HOME": p.pw_dir, "USER": p.pw_name, "LC_ALL": "C.UTF-8",
               "XDG_RUNTIME_DIR": self.run, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={self.run}/bus"}
        who = {"user": p.pw_uid, "group": p.pw_gid, "extra_groups": os.getgrouplist(p.pw_name, p.pw_gid)} if os.geteuid() == 0 else {}
        return {"env": env, "cwd": "/", **who}

    def ask(self, *cmd, timeout=4):
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, **self.args())
        if r.returncode:
            raise OSError(f"{cmd[0]}: {r.stderr.strip()[:200]}")
        return r.stdout

    def start(self, *cmd, **kw):
        return subprocess.Popen(cmd, **{"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, **kw}, **self.args())

    def here(self):
        return os.path.exists(self.run + "/pulse/native")


def pick(sinks):
    """The phone's own speaker, also with headphones or a Bluetooth speaker connected. Only this one is ever turned up."""
    own = [s for s in sinks if s["name"].startswith("alsa_output.platform-")]
    return next((s for s in own if "speaker" in s["name"].lower()), own[0] if own else None)


class Volume:
    """The speaker up for the alarm, and back afterwards."""

    def __init__(self, user):
        self.user = user

    def up(self, sink):
        if not os.path.exists(SAVED):
            try:
                inputs = [i["index"] for i in json.loads(self.user.ask("pactl", "-f", "json", "list", "sink-inputs")) if i["sink"] == sink["index"] and not i["mute"]]
            except (OSError, ValueError, LookupError, subprocess.SubprocessError):
                inputs = []
            old = {"sink": sink["name"], "mute": bool(sink["mute"]), "volume": [str(int(c["value"])) for c in sink["volume"].values()], "inputs": inputs}
            with open(SAVED + ".new", "w") as f:
                json.dump(old, f)
            os.replace(SAVED + ".new", SAVED)
            for i in inputs:  # music that still plays would get as loud as the alarm
                self.try_("set-sink-input-mute", str(i), "1")
        self.try_("set-sink-volume", sink["name"], "100%")
        self.try_("set-sink-mute", sink["name"], "0")

    def back(self):
        if not os.path.exists(SAVED) or not self.user.here():
            return
        try:
            with open(SAVED) as f:
                old = json.load(f)
            if not self.try_("set-sink-volume", old["sink"], *old["volume"]):
                return  # the speaker is away, as during a call: next time
            self.try_("set-sink-mute", old["sink"], "1" if old["mute"] else "0")
            for i in old["inputs"]:
                self.try_("set-sink-input-mute", str(i), "0")
        except (ValueError, LookupError, TypeError) as e:
            log(f"the old volume cannot be read: {e}")
        os.unlink(SAVED)

    def try_(self, *cmd):
        try:
            self.user.ask("pactl", *cmd)
            return True
        except (OSError, subprocess.SubprocessError):
            return False


def in_call():
    """nexus-calls keeps the phone awake from the first ring of a call to its end."""
    try:
        return "Nexus calls" in subprocess.run(["busctl", "--system", "--json=short", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                                                "org.freedesktop.login1.Manager", "ListInhibitors"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return False


def gain(seconds):
    """The ear hears steps of the same factor as the same step."""
    return QUIET ** (1 - min(1, seconds / RISE))


class Ringer:
    def __init__(self, uid):
        self.user = User(uid)
        self.volume = Volume(self.user)
        self.thread = None
        self.off = threading.Event()
        self.player = None
        with open(SHARE + "/alarm.raw", "rb") as f:
            self.sound = array.array("h", f.read())
        self.calling = False  # during a call the sound may come out at the owner's ear: soft, whatever else happens

    # -- from outside
    def start(self):
        if not self.thread:
            self.off = threading.Event()
            self.thread = threading.Thread(target=self._run, args=(self.off,), daemon=True)
            self.thread.start()

    def stop(self):
        if self.thread:
            self.off.set()
            p = self.player
            if p:
                p.kill()
            self.thread.join(20)
            self.thread = None

    # -- in its own thread
    def _run(self, off):
        self.calling = in_call()
        watch = threading.Thread(target=self._calls, args=(off,), daemon=True)
        watch.start()
        self.began, failed = time.monotonic(), 0
        buzz = None
        while not off.is_set():
            if self.user.here() and (not buzz or buzz.poll() is not None):
                buzz = self._buzz()
            try:
                self._way(failed)(off)
                failed = 0
            except (OSError, ValueError, LookupError, TypeError, subprocess.SubprocessError) as e:
                if off.is_set():
                    break
                failed += 1
                log(f"no sound this way: {type(e).__name__} {e}")
                off.wait(min(3, 0.3 * failed))
        if buzz and buzz.poll() is None:
            buzz.terminate()
        watch.join(8)

    def _way(self, failed):
        if self.user.here():
            return (self._speaker, self._speaker, self._any, self._file)[failed % 4]
        # Right after a start the session comes in a moment, and would find the speaker taken.
        if time.clock_gettime(time.CLOCK_BOOTTIME) < 90:
            return self._wait
        return self._bare

    def _wait(self, off):
        raise OSError("the session is not there yet")

    def _calls(self, off):
        while not off.is_set():
            off.wait(2)
            self.calling = in_call()

    def _buzz(self):
        try:  # "quiet" is the vibration without feedbackd's own sound
            return self.user.start("fbcli", "-E", "phone-incoming-call", "-P", "quiet", "-t", "60")
        except OSError:
            return None

    def _speaker(self, off):
        sink = pick(json.loads(self.user.ask("pactl", "-f", "json", "list", "sinks")))
        if not sink:
            raise OSError("no speaker")
        ear = "earpiece" in sink["name"].lower()
        if not ear and not self.calling:
            self.volume.up(sink)
        self._stream(off, ["--device=" + sink["name"]], ear)

    def _any(self, off):
        self._stream(off, [], False, 10)  # then look for the speaker again

    def _stream(self, off, to, soft, most=None):
        # dont-reconnect: when a call takes the speaker away, the alarm must not move to the earpiece by itself.
        self._feed(off, soft, lambda **kw: self.user.start("pacat", "-p", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1", "--latency-msec=150", "--client-name=Alarm clock",
                                                           "--stream-name=Alarm", "--property=media.role=alarm", "--property=state.restore-props=false",
                                                           "--property=node.dont-reconnect=true", "--volume=65536", *to, **kw), most)

    def _file(self, off):
        """The plainest way: one ready-made sound."""
        p = self.player = self.user.start("pw-play", "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga")
        if p.wait(20):
            raise OSError("pw-play failed")

    def _bare(self, off):
        """Straight to the sound chip, without the user's session."""
        try:
            subprocess.run(["alsaucm", "-c", "hw:0", "set", "_verb", "HiFi", "set", "_enadev", "Speaker"], stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"alsaucm: {e}")
        self._feed(off, False, lambda **kw: subprocess.Popen(["aplay", "-q", "-D", "plughw:0,0", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-"],
                                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw), bare=True)

    def _feed(self, off, soft, start, most=None, bare=False):
        call = self.calling
        p = self.player = start(stdin=subprocess.PIPE)
        fd, pos = p.stdin.fileno(), 0
        os.set_blocking(fd, False)
        try:
            while not off.is_set():
                if most and pos > most * RATE:
                    return
                if bare and self.user.here():
                    return  # the session has come up: give the speaker to it
                if call != self.calling:
                    return  # a call moves the sound elsewhere: look again
                g = CALL if call or soft else min(BARE if bare else 1, gain(time.monotonic() - self.began))
                if call and pos // len(self.sound) % 3:  # and with long pauses
                    g = 0
                at = pos % len(self.sound)
                part = array.array("h", [int(x * g) for x in self.sound[at:at + CHUNK]])
                pos += len(part)
                self._write(off, p, fd, part.tobytes())
        finally:
            p.kill()
            p.wait()
            try:
                p.stdin.close()
            except OSError:
                pass

    def _write(self, off, p, fd, data):
        while data and not off.is_set():
            if not select.select([], [fd], [], 5)[1]:
                raise OSError("the sound does not move on")
            data = data[os.write(fd, data):]
        if p.poll() is not None:
            raise OSError(f"the player ended with {p.returncode}")


class Hold:
    """Keeps the phone awake. The lock ends with this program, whatever happens to it."""

    def __init__(self):
        self.p = None

    def set(self, want):
        if self.p and self.p.poll() is not None:
            self.p = None
        if want and not self.p:
            try:
                self.p = subprocess.Popen(["systemd-inhibit", "--what=sleep", "--who=Alarm clock", "--why=An alarm rings or is about to", "--mode=block", "cat"],
                                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                log(f"cannot keep the phone awake: {e}")
        elif not want and self.p:
            self.p.stdin.close()
            try:
                self.p.wait(3)
            except subprocess.TimeoutExpired:
                self.p.kill()
            self.p = None
