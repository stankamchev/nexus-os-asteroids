# Only ever touches pytest's own temporary folder. Real system folders are shown to protect(), which changes nothing.
import errno, os, pytest
from files import ops


def put(p, text="x"): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text); return p
def parts(d): return [n for _, ds, fs in os.walk(d) for n in ds + fs if n.startswith(ops.PART)]


def test_listing(home):
    for n in ("b10.txt", "b2.txt", ".secret"): put(home / n)
    put(home / "Zoo/a"); put(home / "Zoo/.h"); (home / "gone").symlink_to("/nowhere/x")
    d = ops.listing(str(home)); assert [i["name"] for i in d["items"]] == ["Zoo", "b2.txt", "b10.txt", "gone"] and d["root"]
    assert d["items"][0]["count"] == 1 and d["items"][3]["broken"]
    assert ops.listing(str(home), True)["items"][0]["count"] == 2
    with pytest.raises(ops.Trouble): ops.listing(str(home / "no"))


def test_odd_names_travel(home):
    raw = os.fsencode(str(home)) + b"/a\xff%20#?\n"; open(raw, "w").close()
    i = ops.listing(str(home))["items"][0]; i["path"].encode("ascii"); assert "\n" not in i["name"]
    assert os.fsencode(ops.dec(i["path"])) == raw
    ops.change_name(ops.dec(i["path"]), "fine"); assert (home / "fine").exists()


@pytest.mark.parametrize("bad", ["", " ", ".", "..", "a/b", "a\0b", "x" * 256])
def test_bad_names(home, bad):
    with pytest.raises(ops.Trouble): ops.make_folder(str(home), bad)
    assert not list(home.iterdir())


def test_nothing_is_overwritten(home):
    a, b = put(home / "a.txt", "A"), put(home / "b.txt", "B")
    with pytest.raises(FileExistsError): ops.change_name(str(a), "b.txt")
    with pytest.raises(FileExistsError): ops.make_file(str(home), "a.txt")
    put(home / "d/a.txt", "old"); ops.Job().run("copy", [str(a)], str(home / "d")); ops.Job().run("move", [str(a)], str(home / "d"))
    assert sorted((p.name, p.read_text()) for p in (home / "d").iterdir()) == [("a (2).txt", "A"), ("a (3).txt", "A"), ("a.txt", "old")]
    assert b.read_text() == "B" and not a.exists()


def test_copy_keeps_everything(home):
    src = home / "src"; f = put(src / "in/f.sh", "echo"); os.chmod(f, 0o750); os.utime(f, (1000, 1000)); (src / "l").symlink_to("in/f.sh"); (src / "empty").mkdir(); os.mkfifo(src / "pipe")
    (home / "to").mkdir(); j = ops.Job(); j.run("copy", [str(src)], str(home / "to")); t = home / "to/src"
    s = (t / "in/f.sh").stat(); assert s.st_mode & 0o777 == 0o750 and s.st_mtime == 1000 and os.readlink(t / "l") == "in/f.sh" and (t / "empty").is_dir()
    assert len(j.skipped) == 1 and not parts(home)


def test_copy_beside_itself_and_into_itself(home):
    d = home / "d"; put(d / "f"); ops.Job().run("copy", [str(d)], str(home)); assert (home / "d (2)/f").exists()
    (d / "deep").mkdir()
    for mode, to in (("copy", d), ("move", d), ("move", d / "deep"), ("move", home)):
        with pytest.raises(ops.Trouble): ops.Job().run(mode, [str(d)], str(to))
    assert (d / "f").exists()


def test_stop_leaves_no_half_copy(home):
    f = home / "big"; f.write_bytes(b"1" * (20 << 20)); (home / "to").mkdir(); j = ops.Job(); j.tell = lambda d, t: j.stop.set()
    with pytest.raises(ops.Stopped): j.run("copy", [str(f)], str(home / "to"))
    assert not list((home / "to").iterdir()) and f.stat().st_size == 20 << 20


def far(monkeypatch, real=ops.rename):
    def r(a, b):
        if os.path.dirname(a) != os.path.dirname(b): raise OSError(errno.EXDEV, "other storage")
        return real(a, b)
    monkeypatch.setattr(ops, "rename", r)


def test_move_to_other_storage(home, monkeypatch):
    put(home / "d/f", "data"); (home / "usb").mkdir(); far(monkeypatch); ops.Job().run("move", [str(home / "d")], str(home / "usb"))
    assert (home / "usb/d/f").read_text() == "data" and not (home / "d").exists()


def test_failed_move_keeps_the_original(home, monkeypatch):
    put(home / "d/f", "data"); os.mkfifo(home / "d/p"); (home / "usb").mkdir(); far(monkeypatch)
    with pytest.raises(ops.Trouble): ops.Job().run("move", [str(home / "d")], str(home / "usb"))
    assert (home / "d/f").read_text() == "data"
    put(home / "e/f", "data"); monkeypatch.setattr(ops.Job, "_file", lambda *a: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
    with pytest.raises(OSError): ops.Job().run("move", [str(home / "e")], str(home / "usb"))
    assert (home / "e/f").read_text() == "data" and not parts(home)


def test_full_storage_is_noticed_first(home, monkeypatch):
    put(home / "f", "data"); (home / "to").mkdir()
    class V: f_bavail = 0; f_frsize = 4096
    with monkeypatch.context() as m:
        m.setattr(os, "statvfs", lambda p: V)
        with pytest.raises(ops.Trouble, match="free space"): ops.Job().run("copy", [str(home / "f")], str(home / "to"))
    assert not list((home / "to").iterdir())


def test_trash_and_back(home):
    f = put(home / "Ä 100%.txt", "one"); ops.to_trash(str(f)); put(f, "two"); ops.to_trash(str(f)); items = ops.trash_items()
    assert len(items) == 2 and all(i["name"] == "Ä 100%.txt" and i["where"] == "Home" for i in items)
    put(f, "three"); [ops.restore(ops.dec(i["path"])) for i in items]
    assert sorted(p.read_text() for p in home.glob("Ä*")) == ["one", "three", "two"] and not ops.trash_items()
    assert not list((home / ".local/share/Trash/info").iterdir())


def test_restore_makes_the_folder_again(home):
    f = put(home / "d/f"); ops.to_trash(str(f)); (home / "d").rmdir()
    assert ops.restore(ops.dec(ops.trash_items()[0]["path"])) == str(f) and f.exists()


def test_delete_for_ever_stays_inside(home):
    put(home / "d/locked/f"); os.chmod(home / "d/locked", 0o500); keep = put(home / "keep/f"); (home / "d/l").symlink_to(keep); (home / "d/dir").symlink_to(home / "keep")
    ops.to_trash(str(home / "d")); ops.destroy(ops.dec(ops.trash_items()[0]["path"])); assert keep.exists() and not ops.trash_items()
    (home / "l").symlink_to(home / "keep"); ops.destroy(str(home / "l")); assert keep.exists() and not os.path.lexists(home / "l")


def test_the_phone_keeps_what_it_needs(home):
    put(home / "a"); ops.to_trash(str(home / "a")); (home / "up").symlink_to(home.parent)
    for p in ("/", "/proc", str(home), str(home.parent), str(home / "up/home"), str(home / ".local/share/Trash"), str(home / ".local/share/Trash/files")):
        with pytest.raises(ops.Trouble): ops.protect(p)
    ops.protect(str(home / "a")); ops.protect(str(home / "up"))


def test_every_change_asks_protect_first(home, monkeypatch):
    f = str(put(home / "f")); (home / "to").mkdir()
    def no(p): raise ops.Trouble("no")
    monkeypatch.setattr(ops, "protect", no)
    for fn in (ops.to_trash, ops.destroy, lambda p: ops.change_name(p, "x"), lambda p: ops.Job().run("move", [p], str(home / "to"))):
        with pytest.raises(ops.Trouble): fn(f)
        assert os.path.exists(f)


def test_search(home):
    put(home / "Photos/Summer trip 2.jpg"); put(home / "Photos/.hid/summer"); put(home / "notes.txt"); (home / "Photos/loop").symlink_to(home); got = []
    ops.search(str(home), "trip SUMMER", got.extend); assert [(i["name"], i["where"]) for i in got] == [("Summer trip 2.jpg", "Photos")]
    got.clear(); ops.search(str(home), "  ", got.extend); assert got == []


def test_sizes_do_not_follow_links(home):
    put(home / "d/a", "12345"); (home / "d/l").symlink_to("/usr"); assert ops.tree_size(str(home / "d")) < 200


def test_sort(home):
    for n, s, t in (("a.txt", 3, 30), ("b.txt", 1, 20), ("c.txt", 2, 10)): p = put(home / n, "x" * s); os.utime(p, (t, t))
    names = lambda **k: "".join(i["name"][0] for i in ops.listing(str(home), **k)["items"])
    assert [names(), names(down=True), names(by="size"), names(by="date"), names(by="date", down=True)] == ["abc", "cba", "acb", "abc", "cba"]


def test_trash_of_other_storage(home, tmp_path_factory, monkeypatch):
    # Inside the test box /tmp is a storage of its own, and the home's trash is made to look like it is elsewhere.
    monkeypatch.setenv("XDG_DATA_HOME", "/dev/shm/nexus-test"); f = put(home / "on usb.txt", "u"); ops.to_trash(str(f))
    i = [i for i in ops.trash_items() if i["name"] == "on usb.txt"]; assert len(i) == 1 and "/.Trash-" in i[0]["path"]
    assert ops.restore(ops.dec(i[0]["path"])) == str(f) and f.read_text() == "u"


def test_unpack(home):
    import io, tarfile, zipfile
    with zipfile.ZipFile(home / "a b.zip", "w") as z: z.writestr("in/x.txt", "hello")
    (home / "a b").mkdir(); new = ops.Job().unpack(str(home / "a b.zip")); assert new.endswith("a b (2)") and (home / "a b (2)/in/x.txt").read_text() == "hello" and (home / "a b.zip").exists()
    (home / "bad.zip").write_bytes(b"PK\3\4 nonsense")
    with pytest.raises(ops.Trouble, match="damaged"): ops.Job().unpack(str(home / "bad.zip"))
    with tarfile.open(home / "evil.tar", "w") as t:
        for n in ("../../out.txt", "/tmp/abs.txt"): i = tarfile.TarInfo(n); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
        i = tarfile.TarInfo("l"); i.type = tarfile.SYMTYPE; i.linkname = str(home); t.addfile(i); i = tarfile.TarInfo("l/through.txt"); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
    try: ops.Job().unpack(str(home / "evil.tar"))
    except ops.Trouble: pass
    assert not (home / "through.txt").exists() and not (home.parent / "out.txt").exists() and not os.path.exists("/tmp/abs.txt") and not parts(home)


def test_remove_unremovable_folder_raises_permission_error(home):
    put(home / "ro/sub/f")
    os.chmod(home / "ro", 0o500)
    try:
        with pytest.raises(PermissionError):
            ops.remove(str(home / "ro/sub"))
    finally:
        os.chmod(home / "ro", 0o700)
    put(home / "nest/a/b/f")
    os.chmod(home / "nest/a/b", 0o000); os.chmod(home / "nest/a", 0o000)
    ops.remove(str(home / "nest"))
    assert not (home / "nest").exists()
