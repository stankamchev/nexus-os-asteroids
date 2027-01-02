# SPDX-License-Identifier: MIT
"""What the Files app may do to files. Nothing here ever overwrites or silently drops anything."""
import ctypes, errno, grp, mimetypes, os, pwd, re, shutil, stat, subprocess, threading, time
from urllib.parse import quote, unquote_to_bytes

HOME = os.path.realpath(os.path.expanduser("~"))
TRASH = "trash:"
PART = ".nexus-part-"


class Trouble(Exception):
    """A message for the person, plus a code the screens can act on."""
    def __init__(self, text, code=""): super().__init__(text); self.code = code


class Stopped(Exception): pass


# Paths travel percent-encoded: names may hold bytes that are not text, and the result doubles as a file URL.
def enc(p): return p if p.startswith(TRASH) else quote(os.fsencode(p), safe="/")
def dec(s):
    if s.startswith(TRASH): return s
    p = os.fsdecode(unquote_to_bytes(s))
    if not p.startswith("/") or "\0" in p: raise Trouble("That is not a place on this phone.")
    return os.path.normpath(p)
def show(name): return re.sub(r"[\x00-\x1f\x7f\ud800-\udfff]", "\ufffd", name)


def explain(e):
    n = getattr(e, "errno", None)
    return {errno.EACCES: "You are not allowed to do that here.", errno.EPERM: "You are not allowed to do that here.", errno.ENOENT: "It is not there any more.",
            errno.ENOSPC: "The storage is full.", errno.EROFS: "This storage can only be read.", errno.ENAMETOOLONG: "That name is too long.",
            errno.EEXIST: "That name is already taken.", errno.EIO: "The storage reported an error.", errno.ENOTDIR: "That is not a folder."}.get(n, str(e) or "It did not work.")


_libc = ctypes.CDLL(None, use_errno=True)
def rename(a, b):
    """Rename, but never over something that exists, not even something that appeared a moment ago."""
    if _libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 1) == 0: return
    n = ctypes.get_errno()
    if n in (errno.EINVAL, errno.ENOSYS):  # this file system cannot promise it: look first
        if os.path.lexists(b): raise FileExistsError(errno.EEXIST, "exists", b)
        return os.rename(a, b)
    raise OSError(n, os.strerror(n), a)


def split(name):
    m = re.match(r"(.+?)(\.tar\.\w+|\.[^. ]{1,10})$", name)
    return (m[1], m[2]) if m else (name, "")


def free_name(folder, name, isdir=False):
    base, ext = (name, "") if isdir else split(name)
    m = re.match(r"(.*) \((\d+)\)$", base); n = 2
    if m and os.path.lexists(os.path.join(folder, name)): base, n = m[1], int(m[2]) + 1
    new = name
    while os.path.lexists(os.path.join(folder, new)): new = f"{base} ({n}){ext}"; n += 1
    return new


def good_name(name):
    name = name.strip()
    if not name or name in (".", "..") or "/" in name or "\0" in name: raise Trouble("Please use another name, without “/”.")
    if len(os.fsencode(name)) > 255: raise Trouble("That name is too long.")
    return name


def protect(p):
    """Things this app must not move, rename or delete."""
    r, t = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)), os.path.realpath(data_trash())
    if r == "/" or HOME == r or HOME.startswith(r.rstrip("/") + "/") or (t + "/").startswith(r.rstrip("/") + "/") or os.path.dirname(r) in (t, t + "/info") or (os.path.isdir(r) and not os.path.islink(r) and os.path.ismount(r)):
        raise Trouble("The phone needs this folder where it is.", "protected")


# --- looking ---------------------------------------------------------------
SPECIAL = {"DOCUMENTS": "documents", "DOWNLOAD": "downloads", "MUSIC": "music", "PICTURES": "pictures", "VIDEOS": "videos", "DESKTOP": "desktop"}
def user_dirs():
    out = {}
    try:
        for m in re.finditer(r'^XDG_(\w+)_DIR="(.*)"', open(os.path.join(HOME, ".config/user-dirs.dirs")).read(), re.M):
            p = os.path.normpath(m[2].replace("$HOME", HOME))
            if m[1] in SPECIAL and p != HOME: out[p] = SPECIAL[m[1]]
    except OSError: pass
    for n, k in (("Documents", "documents"), ("Downloads", "downloads"), ("Music", "music"), ("Pictures", "pictures"), ("Videos", "videos"), ("Projects", "projects"), ("Work", "work")):
        out.setdefault(os.path.join(HOME, n), k)
    return out


ARCHIVES = (".zip", ".7z", ".rar", ".gz", ".xz", ".zst", ".bz2", ".tar", ".tgz")
CODE = (".py", ".js", ".ts", ".qml", ".lua", ".sh", ".c", ".h", ".cpp", ".rs", ".go", ".json", ".toml", ".yaml", ".yml", ".html", ".css", ".xml")
def kind(name):
    low = name.lower()
    if low.endswith(ARCHIVES): return "archive"
    if low.endswith(CODE): return "code" if not low.endswith(".json") else "file"
    t = (mimetypes.guess_type(name)[0] or "").split("/")[0]
    return {"image": "image", "audio": "music", "video": "videos", "text": "text"}.get(t, "text" if low.endswith((".pdf", ".odt", ".docx", ".doc", ".md", ".epub")) else "file")


def can_unpack(p): return re.search(r"\.(zip|7z|rar|tar|tgz|tar\.\w+)$", p, re.I) is not None


def natural(name): return [(0, int(x), "") if x.isdigit() and x.isascii() else (1, 0, x) for x in re.split(r"(\d+)", name.casefold())]


def count(path, hidden):
    try:
        with os.scandir(path) as it: return sum(1 for e in it if hidden or not e.name.startswith("."))
    except OSError: return -1


def item(path, hidden=False, special=None):
    name = os.path.basename(path) or "/"
    s = os.lstat(path); link = stat.S_ISLNK(s.st_mode); broken = False
    if link:
        try: s = os.stat(path)
        except OSError: broken = True
    d = stat.S_ISDIR(s.st_mode)
    return {"path": enc(path), "name": show(name), "dir": d, "link": link, "broken": broken, "size": -1 if d else s.st_size, "time": int(s.st_mtime),
            "count": count(path, hidden) if d else -1, "kind": (special or {}).get(path, "folder") if d else kind(name)}


def order(items, by, down, size=lambda i: i["size"]):
    items.sort(key=lambda i: natural(i["name"]))
    if by == "size": items.sort(key=size, reverse=not down)
    elif by == "date": items.sort(key=lambda i: i["time"], reverse=not down)
    elif by == "type": items.sort(key=lambda i: split(i["name"])[1].lower(), reverse=down)
    elif down: items.reverse()
    items.sort(key=lambda i: not i["dir"])
    return items


def crumbs(path):
    out, p = [], path
    while True:
        out.append({"name": "Home" if p == HOME else "Phone" if p == "/" else show(os.path.basename(p)), "path": enc(p)})
        if p in (HOME, "/"): break
        p = os.path.dirname(p)
    return out[::-1]


def listing(path, hidden=False, by="name", down=False, size=None):
    if path == TRASH:
        return {"path": TRASH, "title": "Trash", "root": False, "trash": True, "writable": False, "parent": enc(HOME), "crumbs": [{"name": "Home", "path": enc(HOME)}, {"name": "Trash", "path": TRASH}], "items": trash_items()}
    if not os.path.isdir(path): raise Trouble("This folder is not there any more.", "gone")
    special, items = user_dirs(), []
    for name in os.listdir(path):
        if name.startswith(PART) or (name.startswith(".") and not hidden): continue
        try: items.append(item(os.path.join(path, name), hidden, special))
        except OSError: pass  # gone since the folder was read
    order(items, by, down, size or (lambda i: i["size"]))
    c = crumbs(path)
    return {"path": enc(path), "title": c[-1]["name"], "root": path == HOME, "trash": False, "writable": os.access(path, os.W_OK), "parent": "" if path == "/" else enc(os.path.dirname(path)), "crumbs": c, "items": items}


def places():
    out = [{"name": "Home", "path": enc(HOME), "kind": "home"}]
    out += [{"name": show(os.path.basename(p)), "path": enc(p), "kind": k} for p, k in sorted(user_dirs().items()) if os.path.isdir(p)]
    try:
        for base in (f"/run/media/{pwd.getpwuid(os.getuid()).pw_name}", "/mnt"):
            for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                if os.path.ismount(os.path.join(base, n)): out.append({"name": show(n), "path": enc(os.path.join(base, n)), "kind": "drive"})
    except OSError: pass
    out += [{"name": "Phone storage", "path": "/", "kind": "phone"}, {"name": "Trash", "path": TRASH, "kind": "trash"}]
    v = os.statvfs(HOME)
    return {"places": out, "free": v.f_bavail * v.f_frsize, "total": v.f_blocks * v.f_frsize}


def tree_size(path, stop=lambda: False):
    """Everything inside, without following links or entering other storage."""
    total, todo = 0, [path]
    try: dev = os.stat(path).st_dev
    except OSError: return 0
    while todo:
        if stop(): raise Stopped
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    try: s = e.stat(follow_symlinks=False)
                    except OSError: continue
                    if stat.S_ISDIR(s.st_mode):
                        if s.st_dev == dev: todo.append(e.path)
                    else: total += s.st_size
        except OSError: pass
    return total


def info(path):
    s = os.lstat(path); t = os.path.realpath(path) if stat.S_ISLNK(s.st_mode) else ""
    def who(f, n):
        try: return f(n)[0]
        except KeyError: return str(n)
    return {"name": show(os.path.basename(path)), "where": show(os.path.dirname(path)), "size": -1 if stat.S_ISDIR(s.st_mode) else s.st_size, "time": int(s.st_mtime), "rights": stat.filemode(s.st_mode),
            "owner": who(pwd.getpwuid, s.st_uid) + " / " + who(grp.getgrgid, s.st_gid), "target": show(t), "type": "Folder" if stat.S_ISDIR(s.st_mode) else mimetypes.guess_type(path)[0] or "File"}


def search(path, words, found, hidden=False, stop=lambda: False, most=300):
    words = words.casefold().split(); n = 0; todo = [path]; special = user_dirs(); seen = time.monotonic(); batch = []
    while todo and words:
        if stop(): raise Stopped
        here = todo.pop(0)
        try: entries = sorted(os.scandir(here), key=lambda e: natural(e.name))
        except OSError: continue
        for e in entries:
            if e.name.startswith(PART) or (e.name.startswith(".") and not hidden): continue
            if all(w in e.name.casefold() for w in words):
                try: i = item(e.path, hidden, special)
                except OSError: continue
                i["where"] = show(os.path.relpath(here, path)) if here != path else ""; batch.append(i); n += 1
            if e.is_dir(follow_symlinks=False) and here not in ("/proc", "/sys") and e.path not in ("/proc", "/sys", "/dev"): todo.append(e.path)
        if batch and (len(batch) > 20 or time.monotonic() - seen > .2): found(batch); batch = []; seen = time.monotonic()
        if n >= most: break
    if batch: found(batch)
    return n >= most


# --- changing ----------------------------------------------------------------
def make_folder(folder, name): p = os.path.join(folder, good_name(name)); os.mkdir(p); return p
def make_file(folder, name):
    p = os.path.join(folder, good_name(name)); os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)); return p
def change_name(path, name):
    protect(path); name = good_name(name); new = os.path.join(os.path.dirname(path), name)
    if new != path: rename(path, new)
    return new


def remove(path):
    """For ever. Opens folders that only their owner may open, if that is us."""
    path = os.path.normpath(path)
    if os.path.isdir(path) and not os.path.islink(path):
        tried = set()
        def again(fn, p, exc):
            if not isinstance(exc, PermissionError) or p in tried: raise exc
            tried.add(p)
            for q in (os.path.dirname(p), p):
                if not os.path.islink(q) and os.path.isdir(q) and (q == path or q.startswith(path + "/")):
                    os.chmod(q, os.stat(q).st_mode | 0o700)
            shutil.rmtree(p, onexc=again) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
        shutil.rmtree(path, onexc=again)
    else: os.unlink(path)


class Job:
    """Copies or moves. A copy grows under a hidden name and gets its real one only when it is whole."""
    def __init__(self, moved=lambda done, total: None): self.stop = threading.Event(); self.tell = moved; self.done = self.total = 0; self.skipped = []

    def check(self, src, folder):
        r, d = os.path.realpath(src), os.path.realpath(folder)
        if not os.path.lexists(src): raise Trouble("It is not there any more.", "gone")
        if os.path.isdir(src) and not os.path.islink(src) and (d + "/").startswith(r + "/"): raise Trouble("A folder cannot go into itself.")

    def _file(self, a, b, sync):
        with open(a, "rb") as i, open(b, "xb") as o:
            use_sf = True
            while True:
                if self.stop.is_set(): raise Stopped
                if use_sf:
                    try:
                        n = os.sendfile(o.fileno(), i.fileno(), None, 4 << 20)
                    except OSError as e:
                        if e.errno not in (errno.EINVAL, errno.ENOSYS): raise
                        use_sf = False
                        continue
                else:
                    chunk = i.read(4 << 20)
                    if not chunk: break
                    o.write(chunk)
                    n = len(chunk)
                if n == 0: break
                self.done += n; self.tell(self.done, self.total)
            if sync: o.flush(); os.fsync(o.fileno())
        shutil.copystat(a, b)

    def _tree(self, a, b, sync):
        if self.stop.is_set(): raise Stopped
        m = os.lstat(a).st_mode
        if stat.S_ISLNK(m): os.symlink(os.readlink(a), b); shutil.copystat(a, b, follow_symlinks=False)
        elif stat.S_ISDIR(m):
            os.mkdir(b, 0o700)
            for n in os.listdir(a): self._tree(os.path.join(a, n), os.path.join(b, n), sync)
            shutil.copystat(a, b)
        elif stat.S_ISREG(m): self._file(a, b, sync)
        else: self.skipped.append(a)

    def _copy(self, src, folder, sync=False):
        part = os.path.join(folder, PART + str(time.time_ns())); isdir = os.path.isdir(src) and not os.path.islink(src)
        try:
            self._tree(src, part, sync)
            while True:
                new = os.path.join(folder, free_name(folder, os.path.basename(src), isdir))
                try:
                    if os.path.lexists(part): rename(part, new)
                    else: return None
                    return new
                except FileExistsError: pass
        except BaseException:
            if os.path.lexists(part): remove(part)
            raise

    def run(self, mode, sources, folder):
        if not os.path.isdir(folder): raise Trouble("This folder is not there any more.", "gone")
        for s in sources:
            self.check(s, folder)
            if mode == "move":
                protect(s)
                if os.path.realpath(os.path.dirname(s)) == os.path.realpath(folder): raise Trouble("It is already in this folder.")
        dev = os.stat(folder).st_dev
        heavy = [s for s in sources if mode == "copy" or os.lstat(s).st_dev != dev]
        self.total = sum(tree_size(s, self.stop.is_set) if os.path.isdir(s) and not os.path.islink(s) else os.lstat(s).st_size for s in heavy)
        v = os.statvfs(folder)
        if self.total > v.f_bavail * v.f_frsize: raise Trouble("There is not enough free space.")
        out = []
        for s in sources:
            if self.stop.is_set(): raise Stopped
            if mode == "move":
                isdir = os.path.isdir(s) and not os.path.islink(s)
                try:
                    while True:
                        new = os.path.join(folder, free_name(folder, os.path.basename(s), isdir))
                        try: rename(s, new); break
                        except FileExistsError: pass
                    out.append(new); continue
                except OSError as e:
                    if e.errno != errno.EXDEV: raise
            before = len(self.skipped); new = self._copy(s, folder, sync=mode == "move")
            if new: out.append(new)
            if mode == "move":
                if len(self.skipped) > before: raise Trouble("Part of it could not be moved, so the original is still there.")
                remove(s)  # only now: the whole copy is on the other storage
        return out


    def unpack(self, path):
        """Into a new folder beside it. bsdtar refuses names that would lead out of that folder."""
        here = os.path.dirname(path); base = split(os.path.basename(path))[0]; part = os.path.join(here, PART + str(time.time_ns()))
        os.mkdir(part, 0o755)
        try:
            p = subprocess.Popen(["bsdtar", "-x", "--no-same-owner", "--no-same-permissions", "-f", path, "-C", part], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
            said = []; t = threading.Thread(target=lambda: said.append(p.stderr.read(4000)) or p.stderr.read(), daemon=True); t.start()
            while p.poll() is None:
                if self.stop.wait(.1): p.kill(); p.wait(); raise Stopped
            t.join(2); why = "".join(said).lower()
            if p.returncode:
                if os.statvfs(here).f_bavail < 64 or "no space" in why: raise Trouble("The storage is full.")
                raise Trouble("This archive has a password." if "passphrase" in why or "encrypt" in why else "This archive is damaged or of an unknown kind.")
            while True:
                new = os.path.join(here, free_name(here, base, True))
                try: rename(part, new); return new
                except FileExistsError: pass
        except BaseException:
            if os.path.lexists(part): remove(part)
            raise


# --- trash (freedesktop.org trash specification, so other apps see the same one) ---
def data_trash(): return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share"), "Trash")
def top(p):
    p = os.path.realpath(p)
    while not os.path.ismount(p): p = os.path.dirname(p)
    return p


def to_trash(path):
    protect(path); path = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path)); t = data_trash()
    if (path + "/").startswith(t + "/"): raise Trouble("It is already in the trash.")
    os.makedirs(t, 0o700, exist_ok=True); where = path
    if os.lstat(path).st_dev != os.stat(t).st_dev:
        mount = top(os.path.dirname(path)); t = os.path.join(mount, f".Trash-{os.getuid()}"); where = os.path.relpath(path, mount)
        if os.path.islink(t): raise Trouble("This storage has no trash.", "notrash")
    try:
        for d in ("files", "info"): os.makedirs(os.path.join(t, d), 0o700, exist_ok=True)
    except OSError: raise Trouble("This storage has no trash.", "notrash")
    base, ext = split(os.path.basename(path)); n = 1
    while True:
        name = os.path.basename(path) if n == 1 else f"{base}.{n}{ext}"; note = os.path.join(t, "info", name + ".trashinfo")
        try: f = os.open(note, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError: n += 1; continue
        with open(f, "w") as o: o.write(f"[Trash Info]\nPath={quote(os.fsencode(where), safe='/')}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
        try: rename(path, os.path.join(t, "files", name)); return os.path.join(t, "files", name)
        except FileExistsError: os.unlink(note); n += 1
        except OSError as e:
            os.unlink(note)
            if e.errno == errno.EXDEV: raise Trouble("This storage has no trash.", "notrash")
            raise


def trashes():
    out = [(data_trash(), "/")]
    try: lines = open("/proc/self/mounts").read().splitlines()
    except OSError: lines = []
    for l in lines:
        dev, where, fs = l.split(" ")[:3]
        if dev.startswith("/dev/") or fs == "tmpfs":
            where = re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), where).encode("latin-1", "surrogateescape").decode("utf-8", "surrogateescape") if "\\" in where else where
            t = os.path.join(where, f".Trash-{os.getuid()}")
            if (t, where) not in out: out.append((t, where))
    return [(t, r) for t, r in out if os.path.isdir(os.path.join(t, "files")) and not os.path.islink(t)]


def origin_in(path, t, r):
    note = os.path.join(t, "info", os.path.basename(path) + ".trashinfo")
    try: m = re.search(r"^Path=(.*)$", open(note).read(), re.M)
    except OSError: m = None
    return note, os.path.normpath(os.path.join(r, os.fsdecode(unquote_to_bytes(m[1])))) if m else ""


def origin(path):
    for t, r in trashes():
        if os.path.dirname(path) == os.path.join(t, "files"):
            return origin_in(path, t, r)
    raise Trouble("That is not in the trash.")


def trash_items():
    out = []
    for t, r in trashes():
        for n in os.listdir(os.path.join(t, "files")):
            p = os.path.join(t, "files", n)
            try: i = item(p); note, home = origin_in(p, t, r); i["time"] = int(os.stat(note).st_mtime) if os.path.exists(note) else i["time"]
            except OSError: continue
            i["name"] = show(os.path.basename(home) or n); i["where"] = show(os.path.dirname(home)).replace(HOME, "Home", 1) if home else ""; out.append(i)
    return sorted(out, key=lambda i: -i["time"])


def restore(path):
    note, home = origin(path)
    if not home: raise Trouble("Nobody wrote down where this came from. Copy it out instead.")
    folder = os.path.dirname(home); os.makedirs(folder, exist_ok=True)
    while True:
        new = os.path.join(folder, free_name(folder, os.path.basename(home), os.path.isdir(path) and not os.path.islink(path)))
        try: rename(path, new); break
        except FileExistsError: pass
    if os.path.exists(note): os.unlink(note)
    return new


def destroy(path):
    """Delete for ever: from the trash, or from storage that has none."""
    try: note, _ = origin(path)
    except Trouble: note = ""; protect(path)
    remove(path)
    if note and os.path.exists(note): os.unlink(note)
