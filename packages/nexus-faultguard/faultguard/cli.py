# SPDX-License-Identifier: MIT
import argparse
import json
import os
import socket
import subprocess
import sys
import time

from nexuscheck import slot
from perfguard.cli import afresh, describe, hyprctl, open_agent, own_screen, to_agent, toast, turn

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
    code = send(r["case"], with_notes(r["case"], r["prompt"]), cfg := config())
    if code == 0 and shared.plan(cfg) == ["handoff"]:
        subprocess.Popen(["faultguard", "explain", str(r["case"])], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(code)


def with_notes(case, question):
    """Our own notes stay in the owner's folder, so they join here and not in the service."""
    from nexuscheck import notes
    from perfguard.prompt import TASK
    from perfguard.redact import Redactor, identifiers
    from perfguard.fs import Fs
    c = rpc("get_case", case=case)
    words = [c["title"], c["name"], c["unit"], c["frame"], (c.get("package") or {}).get("name"), *c["text"][:3], *c["log"][-3:]]
    return notes.into(question, " ".join(str(x) for x in words if x), TASK, Redactor(identifiers(Fs())).text)[0]


def prompt(a):
    r = rpc("get_prompt", case=a.case, task=not a.facts)
    print(with_notes(r["case"], r["prompt"]))


def own_part(case):
    from nexuscheck import repair
    return repair.own(os.path.expanduser("~"), case)


def fix(a):
    """Open the active agent with the case. It does the work and asks first. Copies of the settings are made before."""
    from nexuscheck import repair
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
    turn("FAULT_GUARD", n, folder, a.json)
    slot.begin(folder, [os.path.expanduser("~/") + x for x in repair.OWN])
    repair.remember(folder)
    rpc("repair_changed", case=n, running=True)
    open_agent(fix_text(n), a.json, "faultguard")


def sync(a):
    """For PERF_GUARD and the next repair: nobody works on this case any more."""
    rpc("repair_changed", case=a.case)


def keep(a):
    from nexuscheck import repair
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
    if s := slot.other("FAULT_GUARD", c["case"]):
        print(slot.words(s))
        sys.exit(slot.BUSY)
    own_screen()
    code = shared.request(a.command, ("faultguard", "approve", str(c["case"]), *("--keep=" + os.path.abspath(p) for p in a.keep)), "FAULT_GUARD", forbidden)
    if code == 0:
        from nexuscheck import repair
        repair.ran(own_part(c["case"]), a.command)
    rpc("repair_changed", case=c["case"], running=True, command=a.command if code == 0 else None)
    time.sleep(0.6)  # the shell goes home when a window closes; then return to the agent
    to_agent()
    sys.exit(code)


WAIT = 65  # a fault that stays away for a minute may be closed


def repeat(a):
    """Do a known repair again, after the owner saw what it is. Needs no AI and no internet."""
    c = rpc("get_case", case=a.case)
    if c["status"] != "OPEN" or not (c.get("known") or {}).get("repeat"):
        sys.exit("there is no repair to repeat for this case")
    turn("FAULT_GUARD", c["case"], own_part(c["case"]))
    try:
        mend_again(c)
    finally:
        slot.release("FAULT_GUARD", c["case"])


def mend_again(c):
    from nexuscheck import repair
    from .dispatch import forbidden, shared
    n, k = c["case"], c["known"]
    old, new = own_part(k["case"]), own_part(n)
    if not (m := repair.read(old)):
        sys.exit("the earlier repair is no longer there")
    slot.begin(new, [os.path.expanduser("~/") + x for x in repair.OWN] + [f["path"] for f in m["files"]])
    repair.remember(new)
    rpc("repair_changed", case=n, running=True)
    did = repair.again(old)
    for command in m.get("commands", []):
        own_screen()
        code = shared.request(command, ("faultguard", "approve", str(n)), "FAULT_GUARD", forbidden)
        if code:
            repair.undo(new)
            rpc("repair_changed", case=n)
            return toast("Stopped halfway. The case can undo it." if rpc("get_case", case=n).get("commands") else "You did not allow it. Nothing was changed." if code == 125
                         else "Something else is being changed right now. Nothing was changed here. Try again in a minute." if code == slot.BUSY else "It did not work this time. Tap FIX IT FOR ME.")
        repair.ran(new, command)
        rpc("repair_changed", case=n, running=True, command=command)
    if bad := [x for x in repair.check(new) if x[0] == "FAIL"]:
        repair.undo(new)
        rpc("repair_changed", case=n)
        return toast(f"It did not pass the check and was put back: {bad[0][2]}")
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


def approve(a):
    """The window that `run` and `undo` open."""
    import shlex
    from nexuscheck import repair
    from .dispatch import forbidden, shared
    tool = ["/usr/bin/nexus-check", "as-root"]
    if a.command:
        note = "The settings and the list of packages are copied first, so it can be undone. Fixed rules check the result and put everything back if it breaks one." + "".join("\nAlso copied: " + p for p in a.keep)
        sys.exit(shared.approve(a.command, a.result, title="FAULT_GUARD // YOUR AGENT ASKS FOR PERMISSION", note=note, refuse=forbidden,
                                real=shlex.join([*tool, "run", str(a.case), a.command, *a.keep])))
    r = rpc("repair_changed", case=a.case)
    sys.exit(shared.approve(describe(r), a.result, title="FAULT_GUARD // UNDO A REPAIR", intro="This is put back as it was before the repair:", refuse=lambda c: None,
                            real=shlex.join([*tool, "undo", str(a.case)])))


def undo(a):
    from nexuscheck import repair
    from .dispatch import shared
    c = rpc("get_case", case=a.case)
    n, folder = c["case"], own_part(c["case"])
    working = turn("FAULT_GUARD", n, folder, ours=True)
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
        if bad == slot.BUSY:
            toast("Something else is being changed right now. Nothing was undone. Try again in a minute.")
            sys.exit(slot.BUSY)
    done_ = repair.undo(folder)
    for path, why in done_:
        print(path + ": " + (why or "put back"))
    if any("/hypr/" in p for p, _ in done_):
        hyprctl("reload")
    if any("/systemd/" in p for p, _ in done_):
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
    rpc("repair_changed", case=n)
    if working:
        afresh(folder)
    else:
        slot.release("FAULT_GUARD", n)
    toast("Undone, but not everything. The report says what." if bad or any(w for _, w in done_) else f"The repair of case {n} is undone.")


def explain(a):
    from .dispatch import ASK
    own_screen()
    try:
        os.execvp("nexus-agent", ["nexus-agent", ASK.format(n=int(a.case))])
    except OSError:
        sys.exit("faultguard: nexus-agent is not installed")


def check(a):
    """Fixed rules, no AI: may the repair of this case stay?"""
    from nexuscheck import cli, repair
    return cli.report(repair.check(own_part(a.case)), "the repair passes the checks")


def done(a):
    if check(a):
        sys.exit(f"Not closed: the repair does not pass the checks. Correct it, or run `faultguard undo {a.case}`.")
    r = rpc("close_case", case=a.case, note=a.note)
    slot.release("FAULT_GUARD", r["case"])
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
    add("prompt", prompt, "print the question for an AI model", case,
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
    add("sync", sync, "for the guards: update a case nobody works on any more", must)
    add("check", lambda a: sys.exit(check(a)), "test the repair of a case with fixed rules", must)
    add("done", done, "close a case that is solved", must, (("note",), {"nargs": "?", "default": "", "help": "what solved it"}))
    add("harmless", harmless, "never report this fault again", must)
    add("audit", audit, "check kernel, libraries and packages", (("--update",), {"action": "store_true", "help": "after a package update: in the background"}))
    add("brief", lambda a: print(rpc("get_brief_line")), "one line for the home screen")
    add("ui", ui, "open the FAULT_GUARD screen", (("--tab",), {"type": int, "choices": [1, 2, 3, 4]}), (("--case",), {"type": int}))
    a = p.parse_args()
    a.fn(a)
