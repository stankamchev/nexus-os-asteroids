#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fake imsd, ModemManager and call audio on the session bus.
Commands on stdin: ims-in NUMBER | ims-out NUMBER | ims-end | mm-in NUMBER | mm-end | answered | changed INTERFACE PROPERTY
    sound MODE SPEAKER MIC (as the real service counts: MIC 1 is on) | sound gone | sound back
    late (the caller is gone when the next call is answered)
Every request it gets is printed."""
import os

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
IMS, MM = "net.catcrafts.IMS1", "org.freedesktop.ModemManager1"
AUDIO, PROPS = "org.mobian_project.CallAudio", "org.freedesktop.DBus.Properties"
VOICE, CALL = MM + ".Modem.Voice", MM + ".Call"


def say(*a):
    print(*a, flush=True)


class Ims(dbus.service.Object):
    calls, n, late = {}, 0, False

    def add(self, number, direction, state):
        Ims.n += 1
        uni = f"ims-call-{Ims.n}"
        p = dbus.Dictionary({"uni": uni, "number": number, "direction": direction, "state": state}, signature="sv")
        self.calls[uni] = p
        self.CallAdded(uni, p)

    def to(self, uni, state):
        if state == "terminated":
            del self.calls[uni]
        else:
            self.calls[uni]["state"] = state
        self.CallStateChanged(uni, state, "")
        if state == "terminated":
            self.CallDeleted(uni)

    @dbus.service.signal(IMS, "sa{sv}")
    def CallAdded(self, uni, p): pass

    @dbus.service.signal(IMS, "sss")
    def CallStateChanged(self, uni, state, reason): pass

    @dbus.service.signal(IMS, "s")
    def CallDeleted(self, uni): pass

    @dbus.service.method(IMS, "", "aa{sv}")
    def GetCalls(self): return dbus.Array(self.calls.values(), signature="a{sv}")

    @dbus.service.method(IMS, "s", "")
    def Accept(self, uni):
        say("ims Accept"); self.to(uni, "terminated" if self.late else "active"); self.late = False

    @dbus.service.method(IMS, "s", "")
    def HangUp(self, uni):
        say("ims HangUp"); self.to(uni, "terminated")

    @dbus.service.method(IMS, "ss", "")
    def SendDtmf(self, uni, tones): say("ims Dtmf", tones)


class MMCall(dbus.service.Object):
    def __init__(self, path, number):
        super().__init__(bus, path)
        self.path, self.state, self.number = path, 3, number

    def to(self, new):
        old, self.state = self.state, new
        self.StateChanged(old, new, 0)

    @dbus.service.signal(CALL, "iiu")
    def StateChanged(self, old, new, reason): pass

    @dbus.service.method(PROPS, "s", "a{sv}")
    def GetAll(self, _): return {"State": dbus.Int32(self.state), "Direction": dbus.Int32(1), "Number": self.number}

    @dbus.service.method(CALL, "", "")
    def Accept(self): say("mm Accept"); self.to(4)

    @dbus.service.method(CALL, "", "")
    def Hangup(self):
        say("mm Hangup"); self.to(7); modem.CallDeleted(self.path); self.remove_from_connection(); modem.call = None


class Modem(dbus.service.Object):
    call = None

    @dbus.service.signal(VOICE, "o")
    def CallAdded(self, path): pass

    @dbus.service.signal(VOICE, "o")
    def CallDeleted(self, path): pass

    @dbus.service.method(VOICE, "", "")
    def HoldAndAccept(self): say("mm HoldAndAccept"); self.call.to(4)


class Manager(dbus.service.Object):
    @dbus.service.method("org.freedesktop.DBus.ObjectManager", "", "a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        calls = dbus.Array([modem.call.path] if modem.call else [], signature="o")
        return {dbus.ObjectPath("/org/freedesktop/ModemManager1/Modem/0"): {VOICE: {"Calls": calls}}}


class Audio(dbus.service.Object):
    """Like asteroids-call-audio: a repeated call mode keeps speaker and mute."""
    mode, speaker, mic = 0, 0, 1

    @dbus.service.method(AUDIO, "u", "b")
    def SelectMode(self, m):
        say("audio mode", int(m))
        if not (m == 1 and self.mode == 1):
            self.mode, self.speaker, self.mic = int(m), 0, 1
        return True

    @dbus.service.method(AUDIO, "b", "b")
    def EnableSpeaker(self, on): say("audio speaker", int(on)); self.speaker = int(on); return True

    @dbus.service.method(AUDIO, "b", "b")
    def MuteMic(self, on): say("audio mute", int(on)); self.mic = int(not on); return True

    @dbus.service.method(PROPS, "s", "a{sv}")
    def GetAll(self, _):
        say("audio asked")
        return {"AudioMode": dbus.UInt32(self.mode), "SpeakerState": dbus.UInt32(self.speaker), "MicState": dbus.UInt32(self.mic)}


class Network(dbus.service.Object):
    @dbus.service.signal(PROPS, "sa{sv}as")
    def PropertiesChanged(self, iface, changed, gone): pass


NM = "org.freedesktop.NetworkManager"
names = [dbus.service.BusName(n, bus) for n in (IMS, MM, AUDIO, NM)]
ims, modem = Ims(bus, "/net/catcrafts/IMS1"), Modem(bus, "/org/freedesktop/ModemManager1/Modem/0")
manager, audio = Manager(bus, "/org/freedesktop/ModemManager1"), Audio(bus, "/org/mobian_project/CallAudio")
network, modem_state = Network(bus, "/org/freedesktop/NetworkManager"), Network(bus, "/org/freedesktop/ModemManager1/Modem/1")
loop = GLib.MainLoop()


def readable(fd, _):
    data = os.read(fd, 4096)
    if not data:
        loop.quit()
        return False
    for line in data.decode().splitlines():
        command(line.split())
    return True


def command(w):
    if w[0] == "ims-in": ims.add(w[1], "incoming", "incoming")
    elif w[0] == "ims-out": ims.add(w[1], "outgoing", "dialing")
    elif w[0] == "answered": ims.to(list(ims.calls)[-1], "active")
    elif w[0] == "ims-end": ims.to(list(ims.calls)[-1], "terminated")
    elif w[0] == "mm-in":
        Ims.n += 1
        modem.call = MMCall(f"/org/freedesktop/ModemManager1/Call/{Ims.n}", w[1]); modem.CallAdded(modem.call.path)
    elif w[0] == "late": ims.late = True
    elif w[0] == "sound":
        if w[1] == "gone": bus.release_name(AUDIO)
        elif w[1] == "back": bus.request_name(AUDIO)
        else: audio.mode, audio.speaker, audio.mic = map(int, w[1:])
        say("sound set")
    elif w[0] == "mm-end": modem.call.Hangup()
    elif w[0] == "changed": (network if w[1].startswith(NM) else modem_state).PropertiesChanged(w[1], {w[2]: dbus.UInt32(2)}, [])


GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, readable)
say("ready")
loop.run()
