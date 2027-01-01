# SPDX-License-Identifier: MIT
"""Gives a greedy program less of the phone. Never stops one, and always undoes itself."""
import os

from .procs import is_critical

NICE, WEIGHT, LAST = 10, 20, 1800


class Throttle:
    def __init__(self, table, root=""):
        self.table, self.root = table, root  # table: Processes
        self.active = {}

    def _threads(self, pid):
        try:
            return [int(t) for t in os.listdir(f"{self.root}/proc/{pid}/task")]
        except OSError:
            return []

    def _leaf(self, pid):
        """The process's own cgroup, if nothing critical lives in it."""
        try:
            with open(f"{self.root}/proc/{pid}/cgroup") as f:
                path = self.root + "/sys/fs/cgroup" + f.read().strip().rpartition("::")[2]
            with open(path + "/cgroup.procs") as f:
                pids = [int(x) for x in f.read().split()]
        except (OSError, ValueError):
            return None
        if any((p := self.table.table.get(x)) is None or is_critical(p) for x in pids):
            return None
        return path if os.path.exists(path + "/cpu.weight") else None

    def family(self, pid):
        out, grew = {pid}, True
        while grew:
            more = {p.pid for p in self.table.table.values() if p.ppid in out} - out
            out |= more
            grew = bool(more)
        return sorted(out)

    def apply(self, pid, start, now):
        p = self.table.table.get(pid)
        if p is None or (start and p.start != start):
            raise ValueError("that process has ended")
        if is_critical(p):
            raise ValueError(f"{p.name} keeps the phone working and is never throttled")
        if pid in self.active:
            return self.active[pid]["told"]
        undo, weight = [], None
        for q in self.family(pid):
            e = self.table.table.get(q)
            if e is None or is_critical(e):
                continue
            for t in self._threads(q):
                try:
                    old = os.getpriority(os.PRIO_PROCESS, t)
                    if old < NICE:
                        os.setpriority(os.PRIO_PROCESS, t, NICE)
                        undo.append((q, t, e.start, old))
                except OSError:
                    pass
        leaf = self._leaf(pid)
        if leaf:
            try:
                with open(leaf + "/cpu.weight") as f:
                    weight = (leaf, f.read().strip())
                with open(leaf + "/cpu.weight", "w") as f:
                    f.write(str(WEIGHT))
            except OSError:
                weight = None
        told = {"pid": pid, "name": p.name, "nice": NICE, "cpu_weight": WEIGHT if weight else None, "threads": len(undo), "minutes": LAST // 60}
        self.active[pid] = {"undo": undo, "weight": weight, "until": now + LAST, "told": told}
        return told

    def undo(self, pid):
        a = self.active.pop(pid, None)
        if not a:
            return False
        for q, t, start, old in a["undo"]:
            e = self.table.table.get(q)
            if e and e.start == start:
                try:
                    os.setpriority(os.PRIO_PROCESS, t, old)
                except OSError:
                    pass
        if a["weight"]:
            try:
                with open(a["weight"][0] + "/cpu.weight", "w") as f:
                    f.write(a["weight"][1])
            except OSError:
                pass
        return True

    def expire(self, now, everything=False):
        for pid in [k for k, a in self.active.items() if everything or now >= a["until"]]:
            self.undo(pid)
