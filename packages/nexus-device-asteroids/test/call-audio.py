#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Unit tests for asteroids-call-audio with mocked D-Bus, GLib, and subprocess."""
import importlib.machinery
import importlib.util
import pathlib
import sys
import types


def load_call_audio():
    # Stub dbus and gi so the test runs in any Python environment without
    # touching the host's D-Bus session, systemd, or audio stack.
    dbus_mod = types.ModuleType("dbus")
    dbus_mod.UInt32 = int
    dbus_mod.Boolean = bool

    class _Dict(dict):
        def __init__(self, data=(), signature=None):
            super().__init__(data)
            self.signature = signature

    class _Array(list):
        def __init__(self, data=(), signature=None):
            super().__init__(data)
            self.signature = signature

    dbus_mod.Dictionary = _Dict
    dbus_mod.Array = _Array

    exc_mod = types.ModuleType("dbus.exceptions")

    class DBusException(Exception):
        def __init__(self, msg, name=None):
            super().__init__(msg)
            self.name = name

    exc_mod.DBusException = DBusException
    dbus_mod.exceptions = exc_mod

    ml_mod = types.ModuleType("dbus.mainloop")
    ml_glib_mod = types.ModuleType("dbus.mainloop.glib")
    ml_glib_mod.DBusGMainLoop = lambda **k: None
    ml_mod.glib = ml_glib_mod
    dbus_mod.mainloop = ml_mod

    svc_mod = types.ModuleType("dbus.service")

    class _Object:
        def __init__(self, bus, path):
            self.bus = bus
            self.path = path

    svc_mod.Object = _Object
    svc_mod.BusName = lambda *a, **k: None
    svc_mod.method = lambda *a, **k: (lambda fn: fn)
    svc_mod.signal = lambda *a, **k: (lambda fn: fn)
    dbus_mod.service = svc_mod

    timers = {}
    started = []
    removed = []
    next_id = [1]

    class _GLib:
        @staticmethod
        def timeout_add(ms, cb):
            tid = next_id[0]
            next_id[0] += 1
            timers[tid] = cb
            started.append((tid, ms, cb))
            return tid

        @staticmethod
        def source_remove(tid):
            removed.append(tid)
            return timers.pop(tid, None) is not None

    gi_mod = types.ModuleType("gi")
    gi_repo = types.ModuleType("gi.repository")
    gi_repo.GLib = _GLib
    gi_mod.repository = gi_repo

    for name, mod in (
        ("dbus", dbus_mod),
        ("dbus.exceptions", exc_mod),
        ("dbus.mainloop", ml_mod),
        ("dbus.mainloop.glib", ml_glib_mod),
        ("dbus.service", svc_mod),
        ("gi", gi_mod),
        ("gi.repository", gi_repo),
    ):
        sys.modules[name] = mod

    path = pathlib.Path(__file__).resolve().parent.parent / "asteroids-call-audio"
    loader = importlib.machinery.SourceFileLoader("asteroids_call_audio", str(path))
    spec = importlib.util.spec_from_loader("asteroids_call_audio", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod, timers, started, removed


mod, timers, started, removed = load_call_audio()

cmds = []
echo_ready = [False]


class _Res:
    def __init__(self, stdout=""):
        self.returncode = 0
        self.stdout = stdout
        self.stderr = ""


def fake_run(cmd, **kwargs):
    cmds.append(list(cmd))
    if cmd[:3] == ["pactl", "list", "short"]:
        return _Res(f"42\t{mod.ECHO_SOURCE}\tPipeWire\ts32le 1ch 48000Hz\tRUNNING\n" if echo_ready[0] else "")
    return _Res()


mod.subprocess.run = fake_run

svc = mod.CallAudioService(bus=None)
assert cmds == [["systemctl", "--user", "--no-block", "stop", mod.ECHO_UNIT]]
cmds.clear()

# 1. Entering call mode resets to earpiece + unmuted and starts one timer.
assert svc.SelectMode(mod.MODE_CALL) is True
assert int(svc.Get(mod.IFACE, "AudioMode")) == mod.MODE_CALL
assert int(svc.Get(mod.IFACE, "SpeakerState")) == mod.SPEAKER_OFF
assert int(svc.Get(mod.IFACE, "MicState")) == mod.MIC_ON
assert ["pactl", "set-card-profile", mod.CARD_NAME, mod.EARPIECE_PROFILE] in cmds
assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"] in cmds
assert ["systemctl", "--user", "--no-block", "start", mod.ECHO_UNIT] in cmds
assert len(started) == 1 and len(timers) == 1

# 2. User enables speaker and mutes microphone.
cmds.clear()
assert svc.EnableSpeaker(True) is True
assert svc.MuteMic(True) is True
assert int(svc.Get(mod.IFACE, "SpeakerState")) == mod.SPEAKER_ON
assert int(svc.Get(mod.IFACE, "MicState")) == mod.MIC_OFF
assert ["pactl", "set-card-profile", mod.CARD_NAME, mod.SPEAKER_PROFILE] in cmds
assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1"] in cmds

# 3. Calling SelectMode(1) again while already in call mode must preserve
#    speaker=on, mic=muted, touch no audio routing, and start NO second timer.
cmds.clear()
assert svc.SelectMode(mod.MODE_CALL) is True
assert int(svc.Get(mod.IFACE, "AudioMode")) == mod.MODE_CALL
assert int(svc.Get(mod.IFACE, "SpeakerState")) == mod.SPEAKER_ON
assert int(svc.Get(mod.IFACE, "MicState")) == mod.MIC_OFF
assert cmds == [], f"repeat SelectMode(1) should not touch routing/mute/systemd: {cmds}"
assert len(started) == 1 and len(timers) == 1

# 4. When echo-cancel appears, the single timer applies the preserved mute state.
tid, _ms, cb = started[0]
echo_ready[0] = True
assert cb() is False
timers.pop(tid, None)
assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1"] in cmds

# 5. Leaving call mode restores default speaker + unmuted.
cmds.clear()
assert svc.SelectMode(mod.MODE_DEFAULT) is True
assert int(svc.Get(mod.IFACE, "AudioMode")) == mod.MODE_DEFAULT
assert int(svc.Get(mod.IFACE, "SpeakerState")) == mod.SPEAKER_OFF
assert int(svc.Get(mod.IFACE, "MicState")) == mod.MIC_ON
assert ["systemctl", "--user", "--no-block", "stop", mod.ECHO_UNIT] in cmds
assert ["pactl", "set-card-profile", mod.CARD_NAME, mod.SPEAKER_PROFILE] in cmds
assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"] in cmds

# 6. A fresh call after SelectMode(0) resets cleanly to earpiece + unmuted.
cmds.clear()
echo_ready[0] = False
assert svc.SelectMode(mod.MODE_CALL) is True
assert int(svc.Get(mod.IFACE, "SpeakerState")) == mod.SPEAKER_OFF
assert int(svc.Get(mod.IFACE, "MicState")) == mod.MIC_ON
assert ["pactl", "set-card-profile", mod.CARD_NAME, mod.EARPIECE_PROFILE] in cmds
assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"] in cmds
assert len(started) == 2 and len(timers) == 1

# 7. Hanging up before echo-cancel appears cancels the pending timer cleanly.
active_tid = started[-1][0]
assert svc.SelectMode(mod.MODE_DEFAULT) is True
assert active_tid in removed and len(timers) == 0
