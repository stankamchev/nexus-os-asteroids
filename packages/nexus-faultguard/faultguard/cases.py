# SPDX-License-Identifier: MIT
"""One case for each different fault, however often it happens. Kept as JSON for the program and as Markdown for people."""
import contextlib
import json
import os
import re
import shutil
import time

from nexuscheck import repair
from perfguard.report import acting_as

from . import prompt

KEEP = 200
DAY = 86400


def stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def markdown(c):
    p, where = c.get("package") or {}, " (Android)" if c["android"] else ""
    out = [f"# CASE #{c['case']:03d}: {c['title']}", "", c.get("why", ""), "",
           f"- State: {'open' if c['status'] == 'OPEN' else 'done, ' + (c['note'] or 'no note')}",
           f"- Seen: {c['count']} time{'s' if c['count'] != 1 else ''}, first {stamp(c['first'])}, last {stamp(c['last'])}",
           f"- Where: {c['layer']}{where} // {c['name']}" + (f" // {c['unit']}" if c["unit"] else ""), f"- Kind: {c['code']}, {c['severity']}"]
    if c["frame"]:
        out.append(f"- Place: {c['frame']}")
    if p.get("name"):
        out.append(f"- Package: {p['name']} {p['version']}" + (f", {len(p['altered'])} files differ from the package" if p["altered"] else ", files intact"))
    if p.get("missing"):
        out.append("- Missing libraries: " + ", ".join(p["missing"]))
    if c["earlier"]:
        out.append("- The same fault was closed before: " + ", ".join(f"#{n:03d}" for n in c["earlier"]))
    if k := c.get("known"):
        out.append(f"- Known from case #{k['case']:03d}: {k['note']}")
    fence = lambda rows: ["```", *(x.replace("```", "'''") for x in rows), "```", ""]
    if c["text"]:
        out += ["", "## What was recorded", "", *fence(c["text"])]
    if c["log"]:
        out += ["", "## Log", "", *fence(c["log"])]
    if r := c.get("repair"):
        out += ["", "## Repair", "", {"running": "Started, not finished.", "done": "Done. It can be undone.", "undone": "Undone."}[r["state"]], ""]
        out += [f"- {f['what']}: {f['path']}" for f in r["files"]] + [f"- package {n}: {was or 'not installed'} -> {now or 'removed'}" for n, was, now in r["packages"]]
        out += ["- as administrator: " + x for x in c.get("commands", [])]
        out += [f"- not undone: {n}: {why}" for n, why in r["failed"]]
        out += [""] + [x for f in r["files"] if f["diff"] for x in fence([f["path"], *f["diff"]])]
    if p.get("history"):
        out += ["", "## Last package changes", "", *fence(p["history"])]
    return "\n".join(out + ["", "## Question for an AI model", "", "~~~", c["prompt"], "~~~", ""])


class Cases:
    def __init__(self, folder, reports, uid=None, gid=None):
        self.dir, self.reports, self.uid, self.gid = folder, reports, uid, gid
        self.all, self.open, self.harmless = {}, {}, {}
        self.dirty = set()
        self.needed = lambda: ()  # cases that something learned still refers to
        with acting_as(uid, gid):
            try:
                names = os.listdir(folder)
            except OSError:
                names = []
            for n in names:
                if re.fullmatch(r"case-\d+\.json", n):
                    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                        with open(f"{folder}/{n}") as f:
                            c = json.load(f)
                        self.all[int(c["case"])] = c
                        if c["status"] == "OPEN":
                            self.open[c["fp"]] = c
            with contextlib.suppress(OSError, ValueError):
                with open(folder + "/harmless.json") as f:
                    self.harmless = dict(json.load(f))

    def _write(self, path, text):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(path + ".new", path)

    def add(self, f):
        """A new case for this fault. It is complete, and written, once save() is called."""
        n = max(self.all, default=0) + 1
        c = {**f, "case": n, "first": f["t"], "last": f["t"], "count": 1, "recent": [f["t"]], "status": "OPEN", "note": "", "done": None,
             "earlier": [k for k, x in self.all.items() if x["fp"] == f["fp"]][-5:], "log": [], "package": None, "prompt": "", "repair": None}
        for k in ("t", "cursor", "more"):
            c.pop(k, None)
        safe = re.sub(r"[^\w.@-]+", "_", f["name"])[:40].strip("._") or "fault"
        c["report"] = f"case-{n:03d}-{safe}-{time.strftime('%Y%m%d-%H%M', time.localtime(f['t']))}.md"
        self.all[n] = self.open[f["fp"]] = c
        for old in sorted(self.all)[:-KEEP]:
            if self.all[old]["status"] != "OPEN" and old not in self.needed():
                x = self.all.pop(old)
                with acting_as(self.uid, self.gid):
                    for p in (f"{self.dir}/case-{old:03d}.json", f"{self.reports}/{x['report']}",
                              f"{os.path.dirname(self.dir)}/answers/answer-{old:03d}.md"):
                        with contextlib.suppress(OSError):
                            os.unlink(p)
                    shutil.rmtree(f"{os.path.dirname(self.dir)}/repairs/case-{old:03d}", ignore_errors=True)
                for d in repair.steps(old):
                    shutil.rmtree(d, ignore_errors=True)
        return c

    def again(self, f):
        """The open case of a fault that happened once more, or None."""
        c = self.open.get(f["fp"])
        if c:
            c["count"] += 1
            c["last"] = max(c["last"], f["t"])
            c["recent"] = (c["recent"] + [f["t"]])[-50:]
            if f["severity"] == "CRIT":
                c["severity"] = "CRIT"
            self.dirty.add(c["case"])
        return c

    def save(self, c):
        self.dirty.discard(c["case"])
        c["prompt"] = prompt.build(c)
        with acting_as(self.uid, self.gid):
            self._write(f"{self.dir}/case-{c['case']:03d}.json", json.dumps(c, ensure_ascii=False, indent=1))
            self._write(f"{self.reports}/{c['report']}", markdown(c))

    def flush(self):
        """Counters are written now and then, not at every crash of a program that crashes all the time."""
        for n in list(self.dirty):
            self.save(self.all[n])

    def finish(self, c, note):
        c["status"], c["note"], c["done"] = "DONE", note, time.time()
        self.open.pop(c["fp"], None)
        self.save(c)

    def set_harmless(self, fp, name, on=True):
        if on:
            self.harmless[fp] = name
        else:
            self.harmless.pop(fp, None)
        with acting_as(self.uid, self.gid):
            self._write(self.dir + "/harmless.json", json.dumps(self.harmless))

    def rows(self, closed=False, limit=60):
        keys = ("case", "layer", "android", "name", "code", "title", "severity", "count", "first", "last", "status", "note", "done", "report", "fp")
        found = [c for c in self.all.values() if closed or c["status"] == "OPEN"]
        return [{**{k: c[k] for k in keys}, "repair": (c.get("repair") or {}).get("state")} for c in sorted(found, key=lambda c: -c["last"])[:limit]]


def rate(c, now, seconds=60):
    return sum(1 for t in c["recent"] if t > now - seconds)
