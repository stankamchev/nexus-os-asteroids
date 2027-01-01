import json, os, subprocess, sys, pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Talk:
    def __init__(self, home):
        env = {**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share"), "PYTHONPATH": ROOT}
        self.p = subprocess.Popen([sys.executable, "-c", "from files.helper import main; main()"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.n, self.news = 0, []; self.next(lambda m: m.get("event") == "ready")
    def next(self, want):
        while True:
            m = json.loads(self.p.stdout.readline())
            if want(m): return m
            self.news.append(m)
    def send(self, do, **k): self.n += 1; self.p.stdin.write(json.dumps({"id": self.n, "do": do, **k}) + "\n"); self.p.stdin.flush(); return self.n
    def ask(self, do, **k): n = self.send(do, **k); return self.next(lambda m: m.get("id") == n)


@pytest.fixture
def t(tmp_path): x = Talk(tmp_path); yield x; x.p.stdin.close(); assert x.p.wait(10) == 0


def test_talk(t, tmp_path):
    h = str(tmp_path); (tmp_path / "d").mkdir(); (tmp_path / "d/f").write_text("12345")
    assert t.ask("list", path=h)["items"][0]["name"] == "d"
    assert t.next(lambda m: m.get("event") == "size")["size"] == 5
    assert t.ask("folder", path=h, name="new")["ok"]; assert t.next(lambda m: m.get("event") == "changed")["path"] == h
    assert "taken" in t.ask("folder", path=h, name="new")["error"]
    r = t.ask("trash", paths=[h + "/d", h + "/no"]); assert r["ok"] and r["failed"] == 1 and len(r["paths"]) == 1
    assert t.ask("restore", paths=r["paths"])["paths"] == [h + "/d"]
    assert t.ask("put", mode="copy", paths=[h + "/d"], to=h + "/new")["paths"] == [h + "/new/d"]
    n = t.send("search", path=h, words="f"); t.next(lambda m: m.get("id") == n); assert any(m.get("event") == "found" and m["search"] == n for m in t.news)
    for bad in ({"do": "nonsense"}, {"do": "list", "path": "etc"}, {"do": "list"}): assert t.ask(**bad)["ok"] is False
    t.p.stdin.write("not json\n[1]\n"); assert t.ask("places")["ok"]


def test_closing_leaves_no_half_copy(tmp_path):
    (tmp_path / "big").write_bytes(b"1" * (150 << 20)); (tmp_path / "to").mkdir()
    x = Talk(tmp_path); x.send("put", mode="copy", paths=[str(tmp_path / "big")], to=str(tmp_path / "to")); x.p.stdin.close(); x.p.wait(20)
    assert [n for n in os.listdir(tmp_path / "to") if n != "big"] == []
