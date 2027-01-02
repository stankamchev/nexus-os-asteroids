# SPDX-License-Identifier: MIT
"""Runs beside the screens: one JSON request per line in, answers and news out."""
import ctypes, json, os, queue, select, struct, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from . import ops


class Helper:
    def __init__(self, out):
        self.out, self.lock, self.state_lock = out, threading.Lock(), threading.Lock()
        self.pool = ThreadPoolExecutor(6)
        self.jobs, self.sizes, self.turn = {}, {}, 0
        self.searching = threading.Event()
        self.todo = queue.Queue()
        self.watch = Watch(self.changed)
        threading.Thread(target=self.measure, daemon=True).start()

    def say(self, **m):
        line = json.dumps(m, separators=(",", ":"))
        with self.lock:
            try: self.out.write(line + "\n"); self.out.flush()
            except (BrokenPipeError, ValueError): os._exit(0)

    def changed(self, path):
        with self.state_lock:
            self.sizes.clear()
        self.say(event="changed", path=ops.enc(path))

    def take(self, line):
        try: r = json.loads(line)
        except ValueError: return
        if isinstance(r, dict): self.pool.submit(self.answer, r)

    def answer(self, r):
        n = r.get("id")
        try: self.say(id=n, ok=True, **(getattr(self, "do_" + str(r.get("do")))(r) or {}))
        except ops.Stopped: self.say(id=n, ok=False, code="stopped", error="Stopped.")
        except ops.Trouble as e: self.say(id=n, ok=False, code=e.code, error=str(e))
        except OSError as e: self.say(id=n, ok=False, code="", error=ops.explain(e))
        except Exception as e:
            print("files:", type(e).__name__, e, file=sys.stderr, flush=True)
            self.say(id=n, ok=False, code="", error="Something went wrong inside the app.")

    # looking
    def do_places(self, r): return ops.places()
    def do_info(self, r): return ops.info(ops.dec(r["path"]))

    def do_list(self, r):
        p = ops.dec(r["path"])
        with self.state_lock:
            snap = dict(self.sizes)
        size = lambda i: snap.get(i["path"], 0) if i["dir"] else i["size"]
        d = ops.listing(p, r.get("hidden", False), r.get("by", "name"), r.get("down", False), size)
        with self.state_lock:
            self.turn += 1
            turn = self.turn
        self.watch.set(ops.data_trash() + "/files" if p == ops.TRASH else p)
        for i in d["items"]:
            if not i["dir"]: continue
            if i["path"] in snap: i["size"] = snap[i["path"]]
            if not i["link"]: self.todo.put((turn, i["path"]))
        return d

    def do_size(self, r):
        paths = [ops.dec(p) for p in r["paths"]]
        return {"size": sum(ops.tree_size(p) if os.path.isdir(p) and not os.path.islink(p) else os.lstat(p).st_size for p in paths)}

    def measure(self):
        """Folder sizes, one at a time and with the lowest priority: never in the way of the rest."""
        try: os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        except OSError: pass
        while True:
            turn, p = self.todo.get()
            if turn != self.turn: continue
            try: n = ops.tree_size(ops.dec(p), lambda: turn != self.turn)
            except Exception: continue  # left the folder, or it is gone
            with self.state_lock:
                if len(self.sizes) > 512:
                    self.sizes.clear()
                if self.sizes.get(p) != n:
                    self.sizes[p] = n
                    notify = True
                else:
                    notify = False
            if notify:
                self.say(event="size", path=p, size=n)

    def do_search(self, r):
        with self.state_lock:
            self.searching.set()
            mine = self.searching = threading.Event()
        found = lambda b: mine.is_set() or self.say(event="found", search=r.get("id"), items=b)
        return {"more": ops.search(ops.dec(r["path"]), r["words"], found, r.get("hidden", False), mine.is_set)}
    def do_endsearch(self, r):
        with self.state_lock:
            self.searching.set()

    # changing
    def do_folder(self, r): return {"path": ops.enc(ops.make_folder(ops.dec(r["path"]), r["name"]))}
    def do_file(self, r): return {"path": ops.enc(ops.make_file(ops.dec(r["path"]), r["name"]))}
    def do_rename(self, r): return {"path": ops.enc(ops.change_name(ops.dec(r["path"]), r["name"]))}

    def do_put(self, r):
        last = 0.0
        def tell(done, total):
            nonlocal last
            if time.monotonic() - last > .15:
                last = time.monotonic()
                self.say(event="progress", job=r["id"], done=done, total=total)
        job = self.jobs[r["id"]] = ops.Job(tell)
        try:
            out = job.run("move" if r["mode"] == "move" else "copy", [ops.dec(p) for p in r["paths"]], ops.dec(r["to"]))
            return {"paths": [ops.enc(p) for p in out], "skipped": len(job.skipped)}
        finally: self.jobs.pop(r["id"], None)

    def do_unpack(self, r):
        job = self.jobs[r["id"]] = ops.Job()
        try: return {"path": ops.enc(job.unpack(ops.dec(r["path"])))}
        finally: self.jobs.pop(r["id"], None)
    def do_stop(self, r):
        for j in list(self.jobs.values()): j.stop.set()

    def each(self, paths, fn):
        """Do it to all of them; say what was done even if one fails."""
        done, bad = [], None
        for p in paths:
            try: new = fn(ops.dec(p)); done.append(ops.enc(new) if new else p)
            except ops.Trouble as e: bad = bad or e
            except OSError as e: bad = bad or ops.Trouble(ops.explain(e))
        if bad and not done: raise bad
        return {"paths": done, "failed": len(paths) - len(done), "why": str(bad) if bad else ""}
    def do_trash(self, r): return self.each(r["paths"], ops.to_trash)
    def do_restore(self, r): return self.each(r["paths"], ops.restore)
    def do_destroy(self, r): return self.each(r["paths"], ops.destroy)
    def do_empty(self, r): return self.each([i["path"] for i in ops.trash_items()], ops.destroy)

    def do_open(self, r):
        p = ops.dec(r["path"])
        if not os.path.exists(p): raise ops.Trouble("It is not there any more.", "gone")
        if not os.access(p, os.R_OK): raise ops.Trouble("You are not allowed to open this.")
        if ops.can_unpack(p): return {"unpack": True}
        from gi.repository import Gio  # the same answer as in every other app
        kind = Gio.File.new_for_path(p).query_info("standard::content-type", 0, None).get_content_type()
        if kind == "application/x-zerosize": kind = Gio.content_type_guess(os.fsencode(p).decode(errors="replace"), None)[0]  # nothing in it yet: go by its name
        app = Gio.AppInfo.get_default_for_type(kind, False)
        if not app or not app.get_filename(): raise ops.Trouble("No app on this phone can open this kind of file.", "noapp")
        return {"entry": app.get_filename(), "file": p}  # the screen makes room for it first, then asks for do_launch

    def do_launch(self, r):
        subprocess.Popen(["gio", "launch", r["entry"], r["file"]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd=ops.HOME)


class Watch:
    """Tells when the folder on the screen changes. Sleeps in the kernel until then."""
    MASK = 0x4 | 0x8 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800  # rights, written, moved, made, deleted, itself gone

    def __init__(self, tell):
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(0o2000000)
        self.tell, self.wd, self.path, self.lock = tell, -1, None, threading.Lock()
        if self.fd >= 0: threading.Thread(target=self.run, daemon=True).start()

    def set(self, path):
        with self.lock:
            if self.fd < 0 or (path == self.path and self.wd >= 0): return
            if self.wd >= 0: self.libc.inotify_rm_watch(self.fd, self.wd)
            self.wd = self.libc.inotify_add_watch(self.fd, os.fsencode(path), self.MASK)
            self.path = path

    def run(self):
        while True:
            b = os.read(self.fd, 65536)
            time.sleep(.25)  # many changes at once: tell once
            # Drain any events queued during the debounce sleep so bursts coalesce.
            while select.select([self.fd], [], [], 0)[0]:
                b += os.read(self.fd, 65536)
            with self.lock:
                if self.wd not in self.ids(b): continue
                p = self.path
            self.tell(ops.TRASH if p == ops.data_trash() + "/files" else p)

    @staticmethod
    def ids(b):
        at, out = 0, set()
        while at + 16 <= len(b):
            w, mask, _, n = struct.unpack_from("iIII", b, at)
            at += 16 + n
            if not mask & 0x8000: out.add(w)  # 0x8000: only says that an old watch ended
        return out


def main():
    h = Helper(sys.stdout)
    h.say(event="ready", home=ops.enc(ops.HOME))
    for line in sys.stdin: h.take(line)
    h.searching.set()
    while h.jobs:  # the window was closed: leave no half copies
        for j in list(h.jobs.values()): j.stop.set()
        time.sleep(.02)
    os._exit(0)
