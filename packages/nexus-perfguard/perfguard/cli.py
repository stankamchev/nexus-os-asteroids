# SPDX-License-Identifier: MIT
"""perfguard: the terminal side of PERF_GUARD."""
import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time

from . import SOCKET, __version__, charger

SHELL = os.environ.get("PERFGUARD_SHELL", "/usr/share/nexus-perfguard/shell/quickshell/perfguard")


def rpc(method, timeout=20, **params):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(os.environ.get("PERFGUARD_SOCKET", SOCKET))
    except OSError:
        sys.exit("perfguardd is not running. Start it with: sudo systemctl enable --now perfguardd")
    try:
        s.sendall(json.dumps({"id": 1, "method": method, "params": params}).encode() + b"\n")
        with s.makefile("r", encoding="utf-8") as f:
            r = json.loads(f.readline() or '{"error": "only the phone\'s user and root may ask"}')
    except ConnectionError:
        r = {"error": "only the phone's user and root may ask"}
    except TimeoutError:
        r = {"error": "no answer in time"}
    if r.get("error"):
        sys.exit("perfguard: " + r["error"])
    return r["result"]


def show(v, unit=""):
    return "-" if v is None else f"{v}{unit}"


def status(a):
    s = rpc("get_snapshot")
    if a.json:
        return print(json.dumps(s, indent=1))
    b, soc, psi = s["battery"], s["soc"], s["psi"]
    print(f"SCORE    {s['score']['score']} / 100   drift {s['score']['drift']}%   profile {s['profile']}")
    print(f"STALL    cpu {psi['cpu']['some']['avg10']}%   memory {psi['memory']['full']['avg10']}%   storage {psi['io']['some']['avg10']}%")
    print(f"CPU      {soc['cpu']['load']}%   " + " ".join(f"{c['mhz']}/{c['max']}" for c in soc["cpu"]["clusters"]) + " MHz")
    print(f"GPU      {soc['gpu']['mhz']} / {soc['gpu']['max']} MHz   RAM {soc['ram']['used']} / {soc['ram']['total']} GB   swap {soc['ram']['swap']} GB")
    print(f"HEAT     {show(soc['temp'].get('soc'))} \u00b0C   STORAGE {soc['io']['read']} + {soc['io']['write']} MB/s")
    print(f"BATTERY  {show(b.get('capacity'), '%')} {b['status']}" + (f"   {b['ma']} mA   {b['mw']} mW   {b['pct_hr']} %/h   {b['eta_h']} h left" if b.get("ma") else ""))
    if s["scroll"]:
        print(f"SCROLL   {s['scroll']['app']}: {s['scroll']['fps']} pictures a second, {s['scroll']['lost']}% of the motion lost")
    c = s["culprit"]
    print("SUSPECT  " + (f"{c['name']} ({c['level']}, {c['cpu']}% CPU, {c['wake']} wakes/s)" if c else "none"))
    for u in s["unused"]:
        print(f"UNUSED   {u['name']}: {u['why']}" + (f" Close it: perfguard stop {u['name']}" if u["stop"] else ""))
    print(f"SELF     {s['self']['cpu']}% CPU   {s['self']['rss']} MB")


def usage(a):
    u = rpc("get_usage", days=7 if a.week else 1)
    if a.json:
        return print(json.dumps(u, indent=1))
    if not u["rows"]:
        return print("nothing yet: the phone has been on the cable")
    print(f"{u['pct']}% of the battery ({u['mah']} mAh) in {u['seconds'] / 3600:.1f} h {'this week' if a.week else 'today'}; shares are estimates")
    for r in u["rows"]:
        print(f"{r['pct']:6.1f}%  {r['mah']:7.1f} mAh  {r['name']}")


def battery(a):
    b, h = rpc("get_snapshot")["battery"], rpc("get_battery_history")
    if a.json:
        return print(json.dumps({"now": b, **h}, indent=1))
    print(f"{show(b.get('capacity'), '%')}  {b['status']}  {show(b.get('volts'), ' V')}  {show(b.get('temp'), ' C')}")
    if b.get("ma"):
        print(f"now {b['ma']} mA, {b['mw']} mW, {b['pct_hr']} %/h, about {b['eta_h']} h left")
    if b.get("charger"):
        print("plugged into " + charger.line(b["charger"]))
    for n in h.get("charges", [])[-5:]:
        print(time.strftime("charged %d %b %H:%M, ", time.localtime(n["start"])) + charger.line(n))
    for name, label, ideal in (("active", "in use", 600), ("idle", "screen on, idle", 250)):
        if name in b.get("rolling", {}):
            print(f"{label}: {b['rolling'][name]} mA over 5 min (ideal {ideal} or less)")
    for s in h["sleeps"][-5:]:
        cost = f"{s['ma']} mA (+/- {s['error_ma']}), {s['pct_hr']} %/h" if s["ma"] is not None else "not on battery"
        print(f"slept {s['seconds'] // 60} min: {cost}")
    if not h["sleeps"]:
        print("no sleep of 5 minutes or more measured yet (ideal 65 mA)")


def top(a):
    rows = rpc("get_processes", sort=a.sort, query=a.query or "", limit=a.n)
    if a.json:
        return print(json.dumps(rows, indent=1))
    print(f"{'PID':>7} {'CPU%':>6} {'MB':>6} {'MB/s':>6} {'WAKE/s':>6} {'IMPACT':>6}  NAME  UNIT")
    for r in rows:
        print(f"{r['pid']:>7} {r['cpu']:>6} {r['rss']:>6} {r['io']:>6} {r['wake']:>6} {r['impact']:>6}  {r['name']}  {r['unit']}")


def calibrate(a):
    print(f"Leave the phone alone with the screen on for {a.seconds} s...", flush=True)
    r = rpc("calibrate_baseline", timeout=a.seconds + 60, seconds=a.seconds)
    print(f"Done, from {r['samples']} samples:")
    for k, (ideal, limit) in r["idle"].items():
        print(f"  {k:5} ideal {ideal}  limit {limit}")


def reports(a):
    if a.new:
        return print("case {case}: {path}".format(**rpc("generate_report", timeout=40)))
    if a.list:
        for r in rpc("list_reports", closed=a.all):
            print(f"#{r['case']:03d}  {r['time'][:16]}  {r['kind']:14} {r['culprit']}: {r['title']} ({r['value']} {r['unit']})" + (f"  DONE {r['done']['note']}" if r["done"] else ""))
        return
    r = rpc("get_report", case=a.case)
    if a.json:
        return print(json.dumps(r, indent=1, ensure_ascii=False))
    from .report import markdown
    print(markdown(r))


def prompt(a):
    print(rpc("dispatch_ai_prompt", case=a.case)["prompt"])


def dispatch(a):
    from . import dispatch as d
    cfg = d.config()
    r = rpc("dispatch_ai_prompt", case=a.case)
    sys.exit(d.send(r["case"], r["prompt"], cfg))


def fix(a):
    """Open the active agent with the case; it does the work and asks first."""
    from .dispatch import fix_text
    n = rpc("dispatch_ai_prompt", case=a.case)["case"]
    own_screen()
    try:
        os.execvp("nexus-agent", ["nexus-agent", fix_text(n)])
    except OSError:
        sys.exit("perfguard: nexus-agent is not installed")


def stop(a):
    """Runs as the owner, so it can close only the owner's programs. The daemon itself cannot end anything."""
    from .unused import may_stop
    s = rpc("get_snapshot")
    # The key names exactly one; a name can be shared, as by Waydroid and its own launcher.
    found = [g for g in s["groups"] if a.name == g["key"]] or [g for g in s["groups"] if a.name == g["name"]]
    if not found:
        sys.exit(f"{a.name} is not running")
    if len(found) > 1:
        sys.exit("more than one matches: " + ", ".join(g["key"] for g in found))
    g = found[0]
    if not may_stop(g):
        sys.exit(f"{g['name']} belongs to the system and is left alone")

    procs = [p for p in rpc("get_processes", limit=1000) if p["key"] == g["key"]]
    if g["key"] == "waydroid":
        try:
            subprocess.run(["waydroid", "session", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        mine = {p["pid"] for p in procs}
        for p in procs:
            if p["ppid"] not in mine:
                try:
                    if alive(p):
                        os.kill(p["pid"], signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    sys.exit(f"{g['name']} is not yours to stop")
    for _ in range(16):
        time.sleep(0.5)
        if not any(alive(p) for p in procs):
            print(f"{g['name']} is closed" + (f", {g['rss'] / 1024:.1f} GB free again" if g["rss"] > 300 else ""))
            return
    sys.exit(f"{g['name']} did not close")


def alive(p):
    """Still the same program, not another one that got its number."""
    try:
        with open(f"/proc/{p['pid']}/stat") as f:
            f = f.read().rpartition(")")[2].split()
        return f[0] != "Z" and int(f[19]) == p["start"]
    except OSError:
        return False


def fine(a):
    names = rpc("set_fine", name=a.name, fine=not a.undo)
    print("never pointed out as unused: " + (", ".join(names) or "nothing"))


def done(a):
    r = rpc("close_case", case=a.case, note=a.note)
    print(f"case {r['case']} is done and off the list")


def run(a):
    from .dispatch import request
    own_screen()
    code = request(a.command)
    time.sleep(0.6)  # the shell goes home when a window closes; then return to the agent
    hyprctl("dispatch", "hl.dsp.focus({ window = 'class:^nexus-agent$' })")
    sys.exit(code)


def approve(a):
    from .dispatch import approve as window
    sys.exit(window(a.command, a.result))


def throttle(a):
    r = rpc("throttle_target", pid=a.pid)
    print(f"{r['name']} gets less processor time for {r['minutes']} minutes. Undo: perfguard unthrottle {a.pid}")


def hyprctl(*args):
    try:
        return subprocess.run(["hyprctl", *args], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def own_screen():
    """Every window gets a screen of its own."""
    # Started from a pop-up, Hyprland would put our window on the screen that was open when the button was pressed.
    os.environ.pop("HL_INITIAL_WORKSPACE_TOKEN", None)
    try:
        busy = json.loads(hyprctl("-j", "activeworkspace"))["windows"] > 0
    except (ValueError, KeyError, TypeError):
        busy = False
    if busy:
        hyprctl("dispatch", "hl.dsp.focus({ workspace = 'emptynm' })")


def ui(a):
    """Bring the open window forward, or start it on a screen of its own."""
    tab = a.tab or (3 if a.case else 1)
    call = ["qs", "ipc", "-p", SHELL, "call", "perfguard", "open", str(tab), str(a.case or 0)]
    if subprocess.run(call, capture_output=True).returncode == 0:
        hyprctl("dispatch", "hl.dsp.focus({ window = 'class:^nexus-perfguard$' })")
        return
    own_screen()
    env = {**os.environ, "QSG_RHI_BACKEND": os.environ.get("PERFGUARD_RHI", "vulkan"), "QS_APP_ID": "nexus-perfguard",
           "PERFGUARD_TAB": str(tab), "PERFGUARD_CASE": str(a.case or 0)}
    os.execvpe("qs", ["qs", "-p", SHELL], env)


def main():
    p = argparse.ArgumentParser(prog="perfguard", description="Performance, battery and process forensics for Nexus-OS")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, text, *args):
        q = sub.add_parser(name, help=text)
        q.set_defaults(fn=fn)
        for names, kw in args:
            q.add_argument(*names, **kw)

    js = (("--json",), {"action": "store_true"})
    case = (("case",), {"nargs": "?", "type": int, "help": "case number (default: the latest)"})
    latest = (("--latest",), {"action": "store_true", "help": "the latest case (the default)"})
    add("status", status, "score, stalls, heat and battery now", js)
    add("battery", battery, "drain now, and what each sleep cost", js)
    add("usage", usage, "what used the battery, by app", (("--week",), {"action": "store_true"}), (("--json",), {"action": "store_true"}))
    add("top", top, "every process, by impact", js, (("-n",), {"type": int, "default": 20}), (("query",), {"nargs": "?"}),
        (("--sort",), {"choices": ["impact", "cpu", "rss", "io", "wake", "gpu", "pid", "name"], "default": "impact"}))
    add("calibrate", calibrate, "learn this phone's quiet state", (("--seconds",), {"type": int, "default": 60}))
    add("report", reports, "show a case, list them, or make one now", case, latest, js, (("--list",), {"action": "store_true"}),
        (("--all",), {"action": "store_true", "help": "with --list: finished cases too"}), (("--new",), {"action": "store_true"}))
    add("prompt", prompt, "print the AI fix prompt of a case", case, latest)
    add("dispatch", dispatch, "send a case's prompt to the AI model", case, latest)
    add("fix", fix, "let the active agent fix a case", case, latest)
    add("stop", stop, "close a program nobody uses", (("name",), {}))
    add("fine", fine, "do not point a program out as unused again", (("name",), {"nargs": "?", "default": ""}), (("--undo",), {"action": "store_true"}))
    add("done", done, "close a case that is solved", (("case",), {"type": int}), (("note",), {"nargs": "?", "default": "", "help": "what solved it"}))
    add("run", run, "for agents: run a command as administrator once the owner allows it", (("command",), {}))
    add("approve", approve, "the window `run` opens", (("result",), {}), (("command",), {}))
    add("throttle", throttle, "give a program less processor time for 30 minutes", (("pid",), {"type": int}))
    add("unthrottle", lambda a: print("undone" if rpc("unthrottle_target", pid=a.pid) else "that one is not throttled"), "undo that", (("pid",), {"type": int}))
    add("brief", lambda a: print(rpc("get_brief_line")), "one line for the home screen")
    add("ui", ui, "open the PERF_GUARD screen", (("--tab",), {"type": int, "choices": [1, 2, 3]}), (("--case",), {"type": int}))
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except (BrokenPipeError, KeyboardInterrupt):
        sys.exit(1)
