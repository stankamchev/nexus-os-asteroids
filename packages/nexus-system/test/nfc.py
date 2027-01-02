#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Drive nfc-open against a stand-in neard, screen and NFC switch. Run inside dbus-run-session."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import types

here = os.path.dirname(os.path.abspath(__file__))
NEARD = '''
import sys, dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
A, P, M = "org.neard.Adapter", "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.ObjectManager"
state = {"Powered": False, "Polling": False}
def say(what): print(what, flush=True)
class Root(dbus.service.Object):
    @dbus.service.method(M, out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        say("asked"); return {"/org/neard/nfc0": {A: state}}
class Adapter(dbus.service.Object):
    def put(self, k, v): state[k] = v; say(f"{k} {v}"); self.PropertiesChanged(A, {k: v}, [])
    @dbus.service.signal(P, signature="sa{sv}as")
    def PropertiesChanged(self, i, c, g): pass
    @dbus.service.method(P, in_signature="ssv")
    def Set(self, i, k, v): self.put(str(k), bool(v))
    @dbus.service.method(A, in_signature="s")
    def StartPollLoop(self, mode): self.put("Polling", True)
    @dbus.service.method(A)
    def StopPollLoop(self): self.put("Polling", False)
bus = dbus.SessionBus(); name = dbus.service.BusName("org.neard", bus); r, a = Root(bus, "/"), Adapter(bus, "/org/neard/nfc0")
say("ready"); GLib.MainLoop().run()
'''
t = tempfile.TemporaryDirectory()
os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
out = open(t.name + "/neard", "w+")
neard = subprocess.Popen([sys.executable, "-c", NEARD], stdout=out)


def put(path, text):
    os.makedirs(os.path.dirname(t.name + path), exist_ok=True)
    with open(t.name + path, "w") as f:
        f.write(text + "\n")


def said():
    return open(out.name).read().split("\n")[:-1]


put("/drm/card0-DSI-1/status", "connected"), put("/drm/card0-DSI-1/dpms", "On")
put("/drm/card0-DP-1/status", "disconnected"), put("/drm/card0-DP-1/dpms", "Off")
put("/rfkill0/type", "nfc"), put("/rfkill0/soft", "0")
os.mkfifo(t.name + "/events")
switch = os.open(t.name + "/events", os.O_RDWR)

loader = importlib.machinery.SourceFileLoader("nfc_open", here + "/../root/usr/lib/nexus/nfc-open")
sys.dont_write_bytecode = True
nfc = importlib.util.module_from_spec(importlib.util.spec_from_loader("nfc_open", loader))
loader.exec_module(nfc)
ran = []
nfc.subprocess = types.SimpleNamespace(run=lambda cmd, **k: ran.append(cmd))
nfc.glob = types.SimpleNamespace(glob=lambda p: [t.name + "/rfkill0"])
nfc.screen_lit.__defaults__ = (t.name + "/drm",)
real_open = os.open
nfc.os.open = lambda p, *a, **k: real_open(t.name + "/events" if p == "/dev/rfkill" else p, *a, **k)
loop = nfc.GLib.MainContext.default()


def until(test, what, secs=9.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        loop.iteration(False)
        if test():
            return
        time.sleep(0.01)
    raise SystemExit(f"FAIL: {what}; neard saw {said()[-6:]}, ran {ran}")


def wait(secs):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        loop.iteration(False)
        time.sleep(0.01)


try:
    until(lambda: said() == ["ready"], "neard starts")
    nfc.GLib.MainLoop = lambda: types.SimpleNamespace(run=lambda: None)
    nfc.main()
    assert ran == [["systemctl", "restart", "neard"]]
    until(lambda: said()[-2:] == ["Powered True", "Polling True"], "powers and polls")
    put("/drm/card0-DSI-1/dpms", "Off")
    until(lambda: said()[-1] == "Polling False", "a dark screen stops it")
    n = len(said()); wait(5)
    assert len(said()) == n, "neard is left alone in the dark"
    subprocess.run(["busctl", "--user", "--address=" + os.environ["DBUS_SESSION_BUS_ADDRESS"], "call", "org.neard", "/org/neard/nfc0", "org.neard.Adapter", "StartPollLoop", "s", "Initiator"], check=True)
    until(lambda: said()[-1] == "Polling False", "what somebody else starts in the dark stops too", 3)
    put("/drm/card0-DSI-1/dpms", "On")
    until(lambda: said()[-1] == "Polling True", "a lit screen polls again", 3)
    put("/rfkill0/soft", "1"); os.write(switch, b"12345678")
    until(lambda: said()[-1] == "Powered False", "the switch powers it off", 1)
    put("/rfkill0/soft", "0"); os.write(switch, b"12345678")
    until(lambda: len(ran) == 2, "switched on: a fresh neard", 1)
    until(lambda: said()[-1] == "Powered True", "and power again", 4)

    # open_uri: ask the shell whether it is locked (not LockedHint), and run xdg-open without "--"
    ipc_result = {"rc": 0, "out": '{"screen":true,"locked":false}\n'}
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[:2] == ["loginctl", "list-sessions"]:
            return types.SimpleNamespace(returncode=0, stdout="1 1000 alice seat0\n")
        if cmd[:2] == ["loginctl", "show-session"]:
            return types.SimpleNamespace(returncode=0, stdout="Type=wayland\nActive=yes\nLockedHint=no\n")
        if "quickshell" in cmd:
            return types.SimpleNamespace(returncode=ipc_result["rc"], stdout=ipc_result["out"])
        return types.SimpleNamespace(returncode=0, stdout="")

    nfc.subprocess = types.SimpleNamespace(run=fake_run, SubprocessError=subprocess.SubprocessError)
    nfc.last.update(uri=None, time=0.0); calls.clear()
    nfc.open_uri("https://example.com")
    ipc_cmds = [c for c in calls if "quickshell" in c]
    open_cmds = [c for c in calls if "xdg-open" in c]
    assert ipc_cmds and "--machine=alice@.host" in ipc_cmds[0] and "--user" in ipc_cmds[0] and "--pipe" in ipc_cmds[0], f"bad ipc call: {calls}"
    assert "--any-display" in ipc_cmds[0] and ipc_cmds[0][-5:] == ["-p", "/usr/share/nexus/shell", "call", "nexus", "status"], f"bad ipc args: {ipc_cmds}"
    assert open_cmds == [["systemd-run", "--quiet", "--collect", "--expand-environment=no", "--machine=alice@.host", "--user", "--", "xdg-open", "https://example.com"]], f"bad xdg-open call: {open_cmds}"
    # URI containing ${HOME} must not expand env vars (needs --expand-environment=no and -- before xdg-open, no -- before URI)
    nfc.last.update(uri=None, time=0.0); calls.clear()
    nfc.open_uri("https://example.com/${HOME}")
    env_open = [c for c in calls if "xdg-open" in c]
    assert env_open == [["systemd-run", "--quiet", "--collect", "--expand-environment=no", "--machine=alice@.host", "--user", "--", "xdg-open", "https://example.com/${HOME}"]], f"bad env-protected xdg-open call: {env_open}"
    ipc_result.update(rc=0, out='warning\n{"screen":true,"locked":false}\n')
    nfc.last.update(uri=None, time=0.0); calls.clear()
    nfc.open_uri("https://example.com/warn")
    assert [c for c in calls if "xdg-open" in c], f"should open despite warning line: {calls}"
    ipc_result.update(rc=0, out='{"screen":true,"locked":true}\n')
    nfc.last.update(uri=None, time=0.0); calls.clear()
    nfc.open_uri("https://example.com/locked")
    assert not [c for c in calls if "xdg-open" in c], f"opened while shell locked: {calls}"
    for rc, out_text in ((1, ""), (0, ""), (0, "not json\n"), (0, '{"screen":true}\n')):
        ipc_result.update(rc=rc, out=out_text)
        nfc.last.update(uri=None, time=0.0); calls.clear()
        nfc.open_uri("https://example.com/fail")
        assert not [c for c in calls if "xdg-open" in c], f"opened when shell failed ({rc}, {out_text!r}): {calls}"
finally:
    neard.kill()
print("nfc-open tests passed")
