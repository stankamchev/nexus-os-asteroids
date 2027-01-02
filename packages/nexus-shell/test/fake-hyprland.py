# SPDX-License-Identifier: MIT
# Stands in for Hyprland's two sockets: fake-hyprland.py FOLDER LOG
# Answers what Quickshell asks, writes down every dispatch and carries out a focus.
# The test's own order "dispatch test:1,3,5@3" sets the workspaces and the focused one.
import json, os, re, selectors, socket, sys

folder, log = sys.argv[1:]
ids, now, listeners = [1], 1, []


def listen(name):
    s = socket.socket(socket.AF_UNIX)
    s.bind(os.path.join(folder, name))
    s.listen(8)
    return s


def workspace(i):
    return {"id": i, "name": str(i), "monitor": "TEST-1", "monitorID": 0, "windows": 0, "hasfullscreen": False,
            "lastwindow": "0x0", "lastwindowtitle": "", "ispersistent": False}


def tell(*lines):
    for c in listeners:
        c.sendall("".join(l + "\n" for l in lines).encode())


def focus(i):
    global now
    now = i
    if i not in ids:
        ids.append(i)
        tell(f"createworkspacev2>>{i},{i}")
    tell(f"workspace>>{i}", f"workspacev2>>{i},{i}", f"focusedmon>>TEST-1,{i}", f"focusedmonv2>>TEST-1,{i}")


def answer(ask):
    global ids
    if "workspaces" in ask:
        return json.dumps([workspace(i) for i in ids])
    if "monitors" in ask:
        return json.dumps([{"id": 0, "name": "TEST-1", "description": "", "width": 1080, "height": 2392, "x": 0, "y": 0, "scale": 2.67,
                            "focused": True, "activeWorkspace": {"id": now, "name": str(now)}, "specialWorkspace": {"id": 0, "name": ""}}])
    if "clients" in ask:
        return "[]"
    if "status" in ask:
        return json.dumps({"configProvider": "lua"})
    if "dispatch" in ask:
        order = ask.split("dispatch ", 1)[1]
        m = re.match(r"test:([-\d,]+)@(-?\d+)", order)
        if m:
            new = [int(i) for i in m[1].split(",")]
            old, ids = ids, new
            tell(*(f"createworkspacev2>>{i},{i}" for i in new if i not in old))
            focus(int(m[2]))
            tell(*(f"destroyworkspacev2>>{i},{i}" for i in old if i not in new))
            return "ok"
        with open(log, "a") as f:
            f.write(order + "\n")
        m = re.fullmatch(r"hl\.dsp\.focus\(\{ workspace = '(\d+)' \}\)", order)
        if m:
            focus(int(m[1]))
        return "ok"
    return "{}"


asks, events = listen(".socket.sock"), listen(".socket2.sock")
wait = selectors.DefaultSelector()
wait.register(asks, selectors.EVENT_READ)
wait.register(events, selectors.EVENT_READ)
while True:
    for key, _ in wait.select():
        c, _ = key.fileobj.accept()
        if key.fileobj is events:
            listeners.append(c)
            continue
        with c:
            ask = c.recv(4096).decode()
            if os.environ.get("TRACE"):
                print(repr(ask), file=sys.stderr, flush=True)
            c.sendall(answer(ask).encode())
