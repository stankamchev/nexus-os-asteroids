# SPDX-License-Identifier: MIT
"""Incident dossiers: written once, never changed, as JSON and as Markdown.
A case that is over gets a done-NNN.json beside it and leaves the list."""
import contextlib
import json
import os
import re
import shutil
import time

from . import __version__, prompt

KEEP = 200


@contextlib.contextmanager
def acting_as(uid, gid):
    """Touch the user's own folders with the user's own rights, never with root's."""
    if uid is None or os.geteuid() != 0:
        yield
        return
    groups = os.getgroups()
    os.setgroups([])
    os.setegid(gid)
    os.seteuid(uid)
    try:
        yield
    finally:
        os.seteuid(0)
        os.setegid(0)
        os.setgroups(groups)


def about(r):
    """What a case is about: the app that stutters, or else the suspect."""
    return (r.get("scroll") or r["culprit"] or {}).get("key")


def build(number, inc, state, processes, logs, redactor, standby=None):
    """Everything known at this moment, with the identifying parts already taken out."""
    r = redactor.clean({
        "case": number, "version": __version__, "time": time.strftime("%Y-%m-%d %H:%M:%S %z"), "kind": inc["kind"], "rule": inc["rule"],
        "title": inc["title"], "value": inc["value"], "limit": inc["limit"], "unit": inc["unit"], "sustained_s": inc["sustained_s"],
        "profile": state["profile"], "score": state["score"], "battery": {k: v for k, v in state["battery"].items() if k != "rolling"},
        "culprit": inc["culprit"], "processes": processes, "standby": standby, "scroll": inc.get("scroll"), "after": inc.get("after"), "seismograph": state["ring"], "logs": logs[-30:],
    })
    r["prompt"] = prompt.build(r)
    return r


def markdown(r):
    c = r["culprit"] or {"name": "unknown", "unit": "-", "pid": 0}
    out = [f"# CASE #{r['case']:03d} // {r['kind']}", "", f"**{r['title']}**", "",
           f"- Time: {r['time']}", f"- Measured: {r['value']} {r['unit']} (limit {r['limit']}), held for {r['sustained_s']} s",
           f"- Workload: {r['profile']}", f"- Score: {r['score']['score']} / 100 (drift {r['score']['drift']}%)",
           f"- Suspect: {c['name']} // {c['unit']} // PID {c['pid']}", *([f"- {r['after']['text']}"] if r.get("after") else []), "", "## Ideal and live", "", "| Figure | Ideal | Live | |", "|---|---|---|---|"]
    out += ["| " + " | ".join(x) + " |" for x in prompt.diff_rows(r["score"])]
    if r["standby"]:
        s = r["standby"]
        out += ["", "## Last sleep", "", f"- {s['seconds'] // 60} min, {s['ma']} mA (+/- {s['error_ma']}), {s['pct_hr']} %/h"]
        out += [f"- {k}: {v['pct']}% in deep sleep, {v['entries']} times" for k, v in s["residency"].items()]
        out += [f"- Wakeup: {k} x{n}" for k, n, _ in s["wakeups"]] + [f"- Interrupt: {k} x{n}" for k, n in s["irqs"]]
    if r["scroll"]:
        s = r["scroll"]
        out += ["", "## Scrolling", "", f"- {s['app']}: {s['fps']} pictures per second of 120, {s['lost']}% of the motion lost",
                f"- {s['holes']} holes, the longest {s['longest_ms']} ms", f"- Cause by measurement: {s['why']}"]
    out += ["", "## Processes", "", "| PID | Parent | Program | Unit | CPU % | MB | MB/s | Wakes/s | Waits in |", "|---|---|---|---|---|---|---|---|---|"]
    for p in r["processes"]:
        cmd = p["cmdline"][:90].replace("|", "/").replace("`", "'")
        out.append(f"| {p['pid']} | {p['ppid']} | `{cmd}` | {p['unit']} | {p['cpu']} | {p['rss_mb']} | {p['io_mb_s']} | {p['wake_s']} | {p['wchan']} |")
    out += ["", "## Last 30 seconds", "", "| s | PSI % | mW | GPU MHz | \u00b0C | FPS while scrolling |", "|---|---|---|---|---|---|"]
    out += [f"| {x['t']} | {x['psi']} | {x['mw'] if x['mw'] is not None else '-'} | {x['gpu']} | {x['temp']} | {x['fps'] if x.get('fps') is not None else '-'} |" for x in r["seismograph"]]
    out += ["", "## Log", "", "```"] + [x.replace("```", "'''") for x in r["logs"]] + ["```", "", "## AI fix prompt", "", "~~~", r["prompt"], "~~~", ""]
    return "\n".join(out)


class Store:
    def __init__(self, folder, uid=None, gid=None):
        self.dir, self.uid, self.gid = folder, uid, gid

    def numbers(self):
        with acting_as(self.uid, self.gid):
            try:
                names = os.listdir(self.dir)
            except OSError:
                return []
        return sorted(int(m[1]) for n in names if (m := re.fullmatch(r"report-(\d+)\.json", n)))

    def next(self):
        return (self.numbers() or [0])[-1] + 1

    def write(self, r):
        with acting_as(self.uid, self.gid):
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            base = f"{self.dir}/report-{r['case']:03d}"
            for ext, text in ((".md", markdown(r)), (".json", json.dumps(r, indent=1, ensure_ascii=False))):
                fd = os.open(base + ext, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
                with os.fdopen(fd, "w") as f:
                    f.write(text)
        for n in self.numbers()[:-KEEP]:
            with acting_as(self.uid, self.gid):
                for p in (f"{self.dir}/report-{n:03d}.json", f"{self.dir}/report-{n:03d}.md",
                          f"{self.dir}/done-{n:03d}.json", f"{os.path.dirname(self.dir)}/answers/answer-{n:03d}.md"):
                    with contextlib.suppress(OSError):
                        os.unlink(p)
                shutil.rmtree(f"{os.path.dirname(self.dir)}/repairs/case-{n:03d}", ignore_errors=True)
        return base + ".json"

    def read(self, number):
        with acting_as(self.uid, self.gid):
            try:
                with open(f"{self.dir}/report-{int(number):03d}.json") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return None

    def finish(self, number, note):
        with acting_as(self.uid, self.gid):
            path = f"{self.dir}/done-{int(number):03d}.json"
            with open(path + ".new", "w") as f:
                json.dump({"time": time.strftime("%Y-%m-%d %H:%M:%S %z"), "note": note}, f, ensure_ascii=False)
            os.replace(path + ".new", path)

    def done(self, number):
        with acting_as(self.uid, self.gid):
            try:
                with open(f"{self.dir}/done-{int(number):03d}.json") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return None

    def latest(self):
        """The newest case that is still open."""
        return next((n for n in reversed(self.numbers()) if not self.done(n)), 0)

    def index(self, limit=30, closed=False):
        out = []
        for n in reversed(self.numbers()):
            if len(out) >= limit:
                break
            done = self.done(n)
            if done and not closed:
                continue
            r = self.read(n)
            if r:
                out.append({"case": n, "time": r["time"], "kind": r["kind"], "title": r["title"], "value": r["value"], "unit": r["unit"],
                            "culprit": (r["culprit"] or {}).get("name", "unknown"), "score": r["score"]["score"], "done": done})
        return out
