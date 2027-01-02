#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Drive bin/nexus-calls against test/fake-phone.py. Run inside dbus-run-session."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time

here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.TemporaryDirectory()
t = tmp.name
os.makedirs(t + "/data/contacts/default"); os.makedirs(t + "/bin")
with open(t + "/data/contacts/default/a.vcf", "w") as f:
    f.write("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Rick D\\, Ops\r\nTEL;TYPE=CELL:+359 88 555 0101\r\nEND:VCARD\r\n")
for tool in ("pw-play", "fbcli", "notify-send"):
    with open(f"{t}/bin/{tool}", "w") as f:
        f.write(f'#!/bin/sh\necho "{tool} start $4" >> {t}/tools\n' + ("" if tool == "notify-send" else "exec sleep 20\n"))
    os.chmod(f"{t}/bin/{tool}", 0o755)
env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"], XDG_DATA_HOME=t + "/data", PATH=t + "/bin:" + os.environ["PATH"])


class Prog:
    def __init__(self, path):
        self.p = subprocess.Popen([sys.executable, path], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.q, self.seen = queue.Queue(), []
        threading.Thread(target=lambda: [self.q.put(x.strip()) for x in self.p.stdout], daemon=True).start()

    def send(self, line):
        self.p.stdin.write(line + "\n"); self.p.stdin.flush()

    def until(self, test, what, secs=5):
        end = time.time() + secs
        while time.time() < end:
            try: line = self.q.get(timeout=max(0.01, end - time.time()))
            except queue.Empty: break
            self.seen.append(line)
            if test(line): return line
        raise SystemExit(f"FAIL: {what}; last lines: {self.seen[-4:]}")


def tools():
    try: return open(t + "/tools").read()
    except OSError: return ""


def state(n, st=None, **kw):
    def test(line):
        s = json.loads(line)
        return len(s["calls"]) == n and (st is None or any(c["state"] == st for c in s["calls"])) and all(s[k] == v for k, v in kw.items())
    return test


phone = Prog(here + "/fake-phone.py"); phone.until(lambda x: x == "ready", "fake phone starts")
nx = Prog(here + "/../bin/nexus-calls"); nx.until(state(0), "empty state first"); time.sleep(0.5)
try:
    # VoLTE: ring, name from contacts, answer, mute, speaker, keypad, hang up
    phone.send("ims-in +359885550101")
    c = json.loads(nx.until(state(1, "incoming"), "incoming VoLTE call"))["calls"][0]
    assert c["name"] == "Rick D, Ops" and c["incoming"], c
    time.sleep(0.4); assert "pw-play" in tools() and "fbcli" in tools(), "rings and vibrates"
    nx.send("accept " + c["id"])
    phone.until(lambda x: x == "audio mode 1", "earpiece before the voice")
    assert "ims Accept" not in phone.seen, "accepted before the earpiece was set"
    phone.until(lambda x: x == "ims Accept", "answer"); nx.until(state(1, "active"), "active")
    time.sleep(0.3); assert subprocess.run(["pgrep", "-f", t + "/bin/pw-play"], capture_output=True).returncode, "ringing stops"
    nx.send("mute on"); phone.until(lambda x: x == "audio mute 1", "mute"); nx.until(state(1, "active", muted=True), "muted")
    nx.send("speaker on"); phone.until(lambda x: x == "audio speaker 1", "speaker"); nx.until(state(1, "active", speaker=True), "speaker on")
    nx.send("dtmf " + c["id"] + " 5"); phone.until(lambda x: x == "ims Dtmf 5", "keypad")
    nx.send("hangup " + c["id"]); phone.until(lambda x: x == "ims HangUp", "hang up")
    phone.until(lambda x: x == "audio mode 0", "audio restored"); nx.until(state(0, muted=False, speaker=False), "all clear")
    assert "notify-send" not in tools(), "an answered call is not a missed one"
    # decline is not a missed call; an unanswered one is
    phone.send("ims-in 0899000111"); c = json.loads(nx.until(state(1, "incoming"), "second call"))["calls"][0]; assert c["name"] == ""
    nx.send("hangup " + c["id"]); nx.until(state(0), "declined"); time.sleep(0.2); assert "notify-send" not in tools(), "declined"
    phone.send("ims-in 0899000111"); nx.until(state(1, "incoming"), "third call"); phone.send("ims-end"); nx.until(state(0), "caller gave up")
    time.sleep(0.3); assert "notify-send" in tools(), "missed call notice"
    # ModemManager call, and a second one while talking
    phone.send("mm-in +359885550101"); c = json.loads(nx.until(state(1, "incoming"), "ModemManager call"))["calls"][0]
    nx.send("accept " + c["id"]); phone.until(lambda x: x == "mm Accept", "mm answer"); nx.until(state(1, "active"), "mm active")
    phone.send("ims-in 0899000111"); nx.until(state(2, "incoming"), "call waiting")
    # a restart picks both up and hangs up nothing
    nx.p.kill(); before = len(phone.seen); nx = Prog(here + "/../bin/nexus-calls"); nx.until(state(2, "active"), "restart finds the calls")
    assert not [x for x in phone.seen[before:] if "ang" in x]
    phone.send("ims-end"); phone.send("mm-end"); nx.until(state(0), "both over")
    # a restart in a call keeps and shows its speaker and mute, and sets nothing anew
    def restart(what, n, **kw):
        global nx
        nx.p.kill(); nx.p.wait(); drain(); at = len(phone.seen)
        nx = Prog(here + "/../bin/nexus-calls"); nx.until(state(n, **kw), what); time.sleep(0.4); drain()
        return [x for x in phone.seen[at:] if x.startswith("audio ") and x != "audio asked"]

    def drain():
        while not phone.q.empty(): phone.seen.append(phone.q.get())

    def sound(s):
        phone.send("sound " + s); phone.until(lambda x: x == "sound set", "the sound is set")
    for kind in ("ims", "mm"):
        phone.send(kind + "-in 0899000111"); c = json.loads(nx.until(state(1, "incoming"), "call before a restart"))["calls"][0]
        nx.send("accept " + c["id"]); nx.until(state(1, "active", muted=False, speaker=False), "answered: earpiece, microphone on")
        drain(); assert [x for x in phone.seen if x.startswith("audio mode")][-2:] == ["audio mode 0", "audio mode 1"], "one change to the earpiece is enough"
        nx.send("mute on"); nx.send("speaker on"); nx.until(state(1, "active", muted=True, speaker=True), "muted, on the loudspeaker")
        assert restart("speaker and mute after a restart", 1, muted=True, speaker=True) == [], "the restart touched the sound of the call"
        assert all(json.loads(x)["muted"] for x in nx.seen if json.loads(x).get("calls")), "shown as not muted for a moment"
        nx.send("speaker off"); nx.until(state(1, "active", muted=True, speaker=False), "speaker off")
        assert restart("only muted", 1, muted=True, speaker=False) == []
        nx.send("mute off"); nx.until(state(1, "active", muted=False), "the microphone is on again")
        assert restart("neither", 1, muted=False, speaker=False) == []
        phone.send(kind + "-end"); phone.until(lambda x: x == "audio mode 0", "the end resets the sound"); nx.until(state(0, muted=False, speaker=False), "over")
    # the call ended meanwhile: nothing of it is left for the next one
    sound("1 1 0"); assert restart("no call", 0) == ["audio mode 0"], "the sound of an ended call stays"
    phone.send("ims-out 0899000111"); nx.until(state(1, "dialing", muted=False, speaker=False), "the next call starts afresh"); phone.until(lambda x: x == "audio mode 1", "on the earpiece")
    phone.send("ims-end"); nx.until(state(0), "over")
    phone.until(lambda x: x == "audio mode 0", "normal again")
    # normal already: left alone, because going there switches on a microphone the owner has off
    assert restart("nothing to do", 0) == []
    # the sound service is not there, or has forgotten the call
    sound("gone"); restart("no call, no sound service", 0); assert nx.p.poll() is None
    phone.send("ims-in 0899000111"); c = json.loads(nx.until(state(1, "incoming"), "a call without it"))["calls"][0]
    nx.send("accept " + c["id"]); nx.until(state(1, "active"), "answered without it"); restart("restart without it", 1, muted=False, speaker=False)
    sound("back"); sound("0 0 1"); assert restart("it was restarted", 1, muted=False, speaker=False) == ["audio mode 1"], "the call gets its sound back"
    phone.send("ims-end"); phone.until(lambda x: x == "audio mode 0", "normal"); nx.until(state(0), "over")
    # answered a moment too late: the sound does not stay in the call
    phone.send("late"); phone.send("ims-in 0899000111"); c = json.loads(nx.until(state(1, "incoming"), "a short call"))["calls"][0]
    nx.send("accept " + c["id"]); phone.until(lambda x: x == "ims Accept", "answer"); phone.until(lambda x: x == "audio mode 0", "normal, though it never was a call"); nx.until(state(0), "over")
    # two commands in one write are both obeyed
    phone.send("ims-in 0899000111"); c = json.loads(nx.until(state(1, "incoming"), "burst call"))["calls"][0]
    nx.send("accept " + c["id"] + "\nhangup " + c["id"]); phone.until(lambda x: x == "ims HangUp", "both commands"); nx.until(state(0), "burst over")
    # outgoing
    phone.send("ims-out 0899000111"); nx.until(state(1, "dialing"), "dialing"); phone.send("answered"); nx.until(state(1, "active"), "picked up"); phone.send("ims-end"); nx.until(state(0), "done")
    nx.send("accept nope"); nx.send("dtmf x 5; rm"); nx.send(""); time.sleep(0.3); assert nx.p.poll() is None, "bad commands are ignored"
    # beside omatel-agent it stays quiet
    import dbus, dbus.service
    b = dbus.bus.BusConnection(os.environ["DBUS_SESSION_BUS_ADDRESS"]); b.request_name("org.omamobile.Phone1"); time.sleep(0.3)
    n = tools().count("pw-play"); phone.send("ims-in 0899000111"); nx.until(state(1, "incoming"), "with the agent"); time.sleep(0.4)
    assert tools().count("pw-play") == n, "no double ringing"
    phone.send("ims-end"); nx.until(state(0), "over")
    # the shell is told when the network changes, and not for every change of a signal's strength
    NM, MM = "org.freedesktop.NetworkManager", "org.freedesktop.ModemManager1"
    for iface, prop, told in ((NM, "ActiveConnections", 1), (NM, "WwanEnabled", 1), (NM + ".Connection.Active", "State", 1), (MM + ".Modem", "AccessTechnologies", 1),
                              (NM + ".AccessPoint", "Strength", 0), (MM + ".Modem", "SignalQuality", 0), (NM, "Checkpoints", 0)):
        while not nx.q.empty(): nx.q.get()
        phone.send(f"changed {iface} {prop}")
        if told: nx.until(lambda x: x == '{"network": true}', f"{prop} is passed on", 2)
        else: time.sleep(0.3); assert nx.q.empty(), f"{prop} is left out"
    # deleting a contact invalidates the cache even when another newer contact file remains
    with open(t + "/data/contacts/default/b.vcf", "w") as f:
        f.write("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Deckard\r\nTEL;TYPE=CELL:+359 88 555 0202\r\nEND:VCARD\r\n")
    future = time.time() + 10
    os.utime(t + "/data/contacts/default/b.vcf", (future, future))
    phone.send("ims-in +359885550101"); c = json.loads(nx.until(state(1, "incoming"), "cached contact before delete"))["calls"][0]
    assert c["name"] == "Rick D, Ops", c
    phone.send("ims-end"); nx.until(state(0), "ended before delete")
    os.unlink(t + "/data/contacts/default/a.vcf")
    phone.send("ims-in +359885550101"); c = json.loads(nx.until(state(1, "incoming"), "deleted contact must not show old name"))["calls"][0]
    assert c["name"] == "", f"deleted contact still cached: {c}"
    phone.send("ims-end"); nx.until(state(0), "ended after delete")
    phone.send("ims-in +359885550202"); c = json.loads(nx.until(state(1, "incoming"), "remaining contact still resolves"))["calls"][0]
    assert c["name"] == "Deckard", c
    phone.send("ims-end"); nx.until(state(0), "ended remaining")
    print("nexus-calls tests passed")
finally:
    nx.p.kill(); phone.p.kill()
