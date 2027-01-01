# SPDX-License-Identifier: MIT
import argparse
import json
import os
import socket
import subprocess
import sys
import time

from perfguard.cli import hyprctl, own_screen

from . import __version__, SOCKET

SHELL = "/usr/share/nexus-faultguard/shell/quickshell/faultguard"


def line(quiet=False):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(120)
    try:
        s.connect(os.environ.get("FAULTGUARD_SOCKET", SOCKET))
    except OSError:
        sys.exit(0 if quiet else "faultguardd is not running. Start it with: sudo systemctl enable --now faultguardd")
    return s


def rpc(method, quiet=False, **params):
    with line(quiet) as s:
        try:
            s.sendall(json.dumps({"id": 1, "method": method, "params": params}).encode() + b"\n")
            with s.makefile("r", encoding="utf-8") as f:
                r = json.loads(f.readline() or '{"error": "only the phone\'s user and root may ask"}')
        except TimeoutError:
            r = {"error": "no answer in time"}
        except ConnectionError:
            r = {"error": "only the phone's user and root may ask"}
    if r.get("error"):
        sys.exit(0 if quiet else "faultguard: " + r["error"])
    return r["result"]


def row(c):
    state = "" if c["status"] == "OPEN" else f"  DONE {c['note']}"
    return f"#{c['case']:03d}  {time.strftime('%m-%d %H:%M', time.localtime(c['last']))}  {c['severity']:4}  {c['title']}" + (" (Android)" if c["android"] else "") + (f"  x{c['count']}" if c["count"] > 1 else "") + state


def status(a):
    s = rpc("get_snapshot")
    if a.json:
        return print(json.dumps(s, indent=1))
    print(f"{s['open']} open, {s['solved']} solved, {s['harmless']} marked as harmless")
    for k, v in s["layers"].items():
        print(f"  {k:10} " + (f"{v['open']} open" + (f", {v['crit']} serious" if v["crit"] else "") if v["open"] else "ok"))
    for c in s["stream"]:
        if c["status"] == "OPEN":
            print(row(c))


def watch(a):
    with line() as s:
        s.settimeout(None)
        s.sendall(b'{"id":1,"method":"subscribe"}\n')
        with s.makefile("r", encoding="utf-8") as f:
            for x in f:
                m = json.loads(x)
                if m.get("event") == "case":
                    print(row(rpc("get_case", case=m["case"])), flush=True)
                elif m.get("event") == "done":
                    print(f"#{m['case']:03d}  done  {m['note']}", flush=True)


def crashes(a):
    for c in rpc("list_cases", closed=a.all):
        print(row(c))


def show(a):
    c = rpc("get_case", case=a.case)
    if a.json:
        return print(json.dumps(c, indent=1, ensure_ascii=False))
    from .cases import markdown
    print(markdown(c))


def modules(a):
    for layer, name, state, text in rpc("get_inventory"):
        if (state != "OK" or a.all) and (not a.query or a.query.lower() in f"{layer} {name} {text}".lower()):
            print(f"{state:4}  {layer:10} {name}: {text}")


def audit(a):
    if a.update:
        rpc("run_audit", quiet=True, update=True, later=True)
        return
    r = rpc("run_audit")
    print(f"{r['found']} problems found, {r['pacnew']} new default settings beside yours")


def dispatch(a):
    from perfguard.dispatch import config
    from .dispatch import ASK, send, shared
    r = rpc("get_prompt", case=a.case)
    code = send(r["case"], r["prompt"], cfg := config())
    if code == 0 and shared.plan(cfg) == ["handoff"]:
        subprocess.Popen(["faultguard", "explain", str(r["case"])], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(code)


def toast(text):
    print(text)
    subprocess.run(["nexus-ipc", "toast", text.upper()], capture_output=True)


def own_part(case):
    from . import repair
    return repair.own(os.path.expanduser("~"), case)


def fix(a):
    """Open the active agent with the case. It does the work and asks first. Copies of the settings are made before."""
    import shutil
    from . import repair
    from .dispatch import fix_text, online, shared
    r = rpc("get_prompt", case=a.case)
    n, folder = r["case"], own_part(r["case"])
    if r["status"] != "OPEN":
        sys.exit("that case is done already")
    if not a.new and (rpc("get_case", case=n).get("known") or {}).get("repeat"):
        return ui(argparse.Namespace(tab=2, case=n), offer=True)  # it is known: show what it was, and ask
    if not online():
        text = "No internet right now. The report is saved, and the repair can start later."
        shared.say("offline", text) if a.json else toast(text)
        sys.exit(3)
    if (repair.read(folder) or {"state": "open"})["state"] != "open":
        shutil.rmtree(folder)  # a new attempt after an undone one
    repair.keep(folder, [os.path.expanduser("~/") + x for x in repair.OWN])
    rpc("repair_changed", case=n, running=True)
    own_screen()
    if a.json:
        subprocess.Popen(["nexus-agent", fix_text(n)], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return shared.say("handoff")
    try:
        os.execvp("nexus-agent", ["nexus-agent", fix_text(n)])
    except OSError:
        sys.exit("faultguard: nexus-agent is not installed")


def keep(a):
    from . import repair
    for p in a.path:
        p = os.path.abspath(os.path.expanduser(p))
        if p == "/" or os.path.expanduser("~").startswith(p):
            sys.exit("name the files you want to change, not a whole home folder")
        repair.keep(own_part(a.case), [p])
        print("kept:", p)


def run(a):
    from .dispatch import forbidden, shared
    c = rpc("get_case", case=a.case)
    if c["status"] != "OPEN":
        sys.exit("that case is done already")
    own_screen()
    code = shared.request(a.command, ("faultguard", "approve", str(c["case"]), *("--keep=" + os.path.abspath(p) for p in a.keep)), "FAULT_GUARD", forbidden)
    if code == 0:
        from . import repair
        repair.ran(own_part(c["case"]), a.command)
    rpc("repair_changed", case=c["case"], running=True, command=a.command if code == 0 else None)
    time.sleep(0.6)  # the shell goes home when a window closes; then return to the agent
    hyprctl("dispatch", "hl.dsp.focus({ window = 'class:^nexus-agent$' })")
    sys.exit(code)


WAIT = 65  # a fault that stays away for a minute may be closed


def repeat(a):
    """Do a known repair again, after the owner saw what it is. Needs no AI and no internet."""
    from . import repair
    from .dispatch import forbidden, shared
    c = rpc("get_case", case=a.case)
    n, k = c["case"], c.get("known") or {}
    if c["status"] != "OPEN" or not k.get("repeat"):
        sys.exit("there is no repair to repeat for this case")
    old, new = own_part(k["case"]), own_part(n)
    import fcntl
    busy = open(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "faultguard-repeat.lock"), "w")
    try:
        fcntl.flock(busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return toast("This repair is already waiting for your password.")
    if not (m := repair.read(old)):
        sys.exit("the earlier repair is no longer there")
    repair.keep(new, [os.path.expanduser("~/") + x for x in repair.OWN] + [f["path"] for f in m["files"]])
    rpc("repair_changed", case=n, running=True)
    did = repair.again(old)
    for command in m.get("commands", []):
        own_screen()
        code = shared.request(command, ("faultguard", "approve", str(n)), "FAULT_GUARD", forbidden)
        if code:
            repair.undo(new)
            rpc("repair_changed", case=n)
            return toast("Stopped halfway. The case can undo it." if rpc("get_case", case=n).get("commands") else "You did not allow it. Nothing was changed." if code == 125 else "It did not work this time. Tap FIX IT FOR ME.")
        repair.ran(new, command)
        rpc("repair_changed", case=n, running=True, command=command)
    if any("/hypr/" in p for p in did):
        hyprctl("reload")
    if c["layer"] == "SYSTEMD" and c["user"]:
        for x in (["daemon-reload"], ["reset-failed", c["unit"]], ["restart", c["unit"]]):
            subprocess.run(["systemctl", "--user", *x], capture_output=True)
    toast("Repaired. Watching for a minute if it holds.")
    time.sleep(WAIT)
    if rpc("get_case", case=n)["status"] != "OPEN":
        return
    with line() as s:  # not rpc(): a refusal is an answer here
        s.sendall(json.dumps({"id": 1, "method": "close_case", "params": {"case": n, "note": k["note"]}}).encode() + b"\n")
        answer = json.loads(s.makefile("r", encoding="utf-8").readline())
    toast("It works again." if "result" in answer else "That did not help this time. Tap FIX IT FOR ME.")


def look(a):
    """For the service, when the owner switched it on: ask the AI what happened, without being told to."""
    from .dispatch import answer_file, online, shared
    if not a.held:  # the phone must not fall asleep in the middle of it
        os.execvp("systemd-inhibit", ["systemd-inhibit", "--what=sleep", "--mode=block", "--who=FAULT_GUARD", "--why=asking the AI about a fault", "faultguard", "look", str(a.case), "--held"])
    for _ in range(6):
        if online():
            break
        time.sleep(5)
    text, fix_ = "", True
    try:
        if shared.plan(shared.config()) != ["handoff"] and subprocess.run(["faultguard", "dispatch", str(a.case)], capture_output=True, timeout=150).returncode == 0:
            with open(answer_file(a.case)) as f:
                text, fix_ = plain(f.read())
    except (OSError, subprocess.TimeoutExpired):
        pass
    rpc("looked", case=a.case, text=text, fix=fix_)


def plain(answer):
    """(the answer without its last line and its marks, whether something needs fixing)"""
    import re
    m = re.search(r"(?im)^\W*FIX:\W*(yes|no)\W*$", answer)
    text = re.sub(r"(?im)^\W*FIX:.*$", "", answer)
    text = re.sub(r"\*\*|(?m:^(#+|\d+\.|-) +)", "", text)
    return re.sub(r"\s*\n\s*", " ", text).strip(), not (m and m[1].lower() == "no")


def rules(a):
    for r in rpc("get_rules"):
        print(f"#{r['case']:03d}  {r['title']}: {r['note']}  " + ("lasts" if r["held"] else "new") + f", good {r['good']}, came back {r['bad']}")


def forget(a):
    fp = next((r["fp"] for r in rpc("get_rules") if r["case"] == a.case), None)
    print("forgotten" if fp and rpc("forget_rule", fp=fp) else "nothing was learned from that case")


def auto(a):
    on = rpc("set_auto", on=a.state == "on") if a.state else rpc("get_snapshot")["auto"]
    print("the AI looks at new faults by itself, at most 5 a day, and changes nothing without your yes" if on else "the AI waits until you ask")


def describe(r):
    """What an undo puts back, for the owner to read."""
    verb = {"new": "remove", "removed": "bring back", "changed": "put back"}
    return "\n".join([f"{verb[f['what']]} {f['path']}" for f in r["files"] if f["admin"] and not f["undone"]] + [f"package {n}: back to {was}" if was else f"package {n}: remove" for n, was, _ in r["packages"]])


def approve(a):
    """The window that `run` and `undo` open."""
    import shlex
    from . import repair
    from .dispatch import forbidden, shared
    tool = ["/usr/bin/python3", "-I", "/usr/lib/nexus-faultguard/faultguard/repair.py"]
    if a.command:
        note = "The settings and the list of packages are copied first, so it can be undone." + "".join("\nAlso copied: " + p for p in a.keep)
        sys.exit(shared.approve(a.command, a.result, title="FAULT_GUARD // YOUR AGENT ASKS FOR PERMISSION", note=note, refuse=forbidden,
                                real=shlex.join([*tool, "run", str(a.case), a.command, *a.keep])))
    r = rpc("repair_changed", case=a.case)
    sys.exit(shared.approve(describe(r), a.result, title="FAULT_GUARD // UNDO A REPAIR", intro="This is put back as it was before the repair:", refuse=lambda c: None,
                            real=shlex.join([*tool, "undo", str(a.case)])))


def undo(a):
    from . import repair
    from .dispatch import shared
    c = rpc("get_case", case=a.case)
    n, folder = c["case"], own_part(c["case"])
    repair.finish(folder)
    r = rpc("repair_changed", case=n)
    if not r or r["state"] != "done" or not (r["files"] or r["packages"]):
        return toast("There is nothing to undo.")
    bad = 0
    if r["admin"]:  # settings of the owner need no password
        own_screen()
        bad = shared.request("", ("faultguard", "approve", str(n)), "FAULT_GUARD", lambda c: None)
        if bad == 125:
            sys.exit("Nothing was undone.")
    done_ = repair.undo(folder)
    for path, why in done_:
        print(path + ": " + (why or "put back"))
    if any("/hypr/" in p for p, _ in done_):
        hyprctl("reload")
    if any("/systemd/" in p for p, _ in done_):
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
    rpc("repair_changed", case=n)
    toast("Undone, but not everything. The report says what." if bad or any(w for _, w in done_) else f"The repair of case {n} is undone.")


def explain(a):
    from .dispatch import ASK
    own_screen()
    try:
        os.execvp("nexus-agent", ["nexus-agent", ASK.format(n=int(a.case))])
    except OSError:
        sys.exit("faultguard: nexus-agent is not installed")


def done(a):
    r = rpc("close_case", case=a.case, note=a.note)
    print("case {case} is done".format(**r))


def harmless(a):
    rpc("set_harmless", case=a.case)
    print("it will not be reported again")


def ui(a, offer=False):
    """Bring the open window forward, or start it on a screen of its own."""
    tab = a.tab or (2 if a.case else 1)
    if subprocess.run(["qs", "ipc", "-p", SHELL, "call", "faultguard", *(["offer"] if offer else ["open", str(tab)]), str(a.case or 0)], capture_output=True).returncode == 0:
        hyprctl("dispatch", "hl.dsp.focus({ window = 'class:^nexus-faultguard$' })")
        return
    own_screen()
    env = {**os.environ, "QSG_RHI_BACKEND": os.environ.get("FAULTGUARD_RHI", "vulkan"), "QS_APP_ID": "nexus-faultguard", "FAULTGUARD_TAB": str(tab), "FAULTGUARD_CASE": str(a.case or 0), "FAULTGUARD_OFFER": "1" if offer else ""}
    os.execvpe("qs", ["qs", "-p", SHELL], env)


def main():
    p = argparse.ArgumentParser(prog="faultguard", description="Crashes, failed services and broken packages on Nexus-OS")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, text, *args):
        q = sub.add_parser(name, help=text)
        q.set_defaults(fn=fn)
        for names, kw in args:
            q.add_argument(*names, **kw)

    js, every = (("--json",), {"action": "store_true"}), (("--all",), {"action": "store_true"})
    case, must = (("case",), {"nargs": "?", "type": int, "help": "case number (default: the latest open one)"}), (("case",), {"type": int})
    add("status", status, "what is broken now", js)
    add("watch", watch, "show faults as they happen")
    add("crashes", crashes, "list the cases, with --all the finished ones too", every)
    add("show", show, "one case in full", case, js)
    add("modules", modules, "kernel modules, services, screens and packages that need a look, with --all every one", (("query",), {"nargs": "?"}), every)
    add("prompt", lambda a: print(rpc("get_prompt", case=a.case, task=not a.facts)["prompt"]), "print the question for an AI model", case,
        (("--facts",), {"action": "store_true", "help": "only what is known, without the question"}))
    add("fix", fix, "repair a case: show the known repair, or let the active agent do it", case, js, (("--new",), {"action": "store_true", "help": "always ask the agent"}))
    add("repeat", repeat, "do the known repair of this fault again", case)
    add("rules", rules, "what was learned from repairs")
    add("forget", forget, "forget what was learned from a case", must)
    add("auto", auto, "let the AI look at new faults by itself", (("state",), {"nargs": "?", "choices": ["on", "off"]}))
    add("look", look, "for the service: ask the AI about a case by itself", must, (("--held",), {"action": "store_true"}))
    add("keep", keep, "for agents: copy files of the owner before changing them", must, (("path",), {"nargs": "+"}))
    add("run", run, "for agents: run a command as administrator once the owner allows it", must, (("command",), {}), (("--keep",), {"action": "append", "default": [], "help": "copy this too"}))
    add("approve", approve, "the window `run` and `undo` open", must, (("result",), {}), (("command",), {}), (("--keep",), {"action": "append", "default": []}))
    add("undo", undo, "put back what the repair of a case changed", must)
    add("dispatch", dispatch, "ask the AI model", case)
    add("explain", explain, "let the active agent explain a case without changing anything", must)
    add("done", done, "close a case that is solved", must, (("note",), {"nargs": "?", "default": "", "help": "what solved it"}))
    add("harmless", harmless, "never report this fault again", must)
    add("audit", audit, "check kernel, libraries and packages", (("--update",), {"action": "store_true", "help": "after a package update: in the background"}))
    add("brief", lambda a: print(rpc("get_brief_line")), "one line for the home screen")
    add("ui", ui, "open the FAULT_GUARD screen", (("--tab",), {"type": int, "choices": [1, 2, 3, 4]}), (("--case",), {"type": int}))
    a = p.parse_args()
    a.fn(a)
