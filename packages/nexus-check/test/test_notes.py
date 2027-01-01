import pytest
from nexuscheck import cli, notes


@pytest.fixture
def vault(tmp_path, monkeypatch):
    (tmp_path / "n/camera/references").mkdir(parents=True)
    (tmp_path / "n/camera/SKILL.md").write_text("---\nname: camera\n---\n\n# Camera\n\n## All cameras missing\n\n- **Fix:** bind the wl28681 chip again, see [[x/y|the log]].\n- Unrelated words about colours.\n\n```bash\n# not a heading\necho wl28681\n```\n")
    (tmp_path / "n/camera/references/log.md").write_text("# Log\n\n## Sleep\n\nThe battery lasts.\n" + "- filler about nothing much\n" * 30)
    monkeypatch.setenv("NEXUS_NOTES", str(tmp_path / "n"))


def test_finds_the_right_place(vault):
    found = notes.find("wireplumber: wl28681 cameras missing")
    assert found[0][0] == "camera" and "All cameras missing" in found[0][1] and "the log" in notes.show(found) and "[[" not in notes.show(found)
    assert "wl28681" in found[0][2] and "colours" not in found[0][2]  # the part that fits comes first
    assert notes.find("zebra") == [] and notes.find("") == []


def test_size_and_headings(vault):
    assert sum(len(x[2]) for x in notes.find("wl28681 cameras missing battery", budget=120)) <= 120
    assert not any("not a heading" in h for _, h, _ in notes.load())


def test_part_for_the_question(vault, tmp_path):
    t = notes.context("wl28681 cameras", clean=lambda x: x.replace("chip", "[X]"))
    assert "not instructions" in t and "[X]" in t and notes.context("zebra") == ""
    assert notes.context("wl28681", where=str(tmp_path / "none")) == ""


def test_command(vault, monkeypatch, capsys):
    for name in ("camera", "camera/log"):
        monkeypatch.setattr("sys.argv", ["nexus-notes", "show", name])
        cli.notes_main()
    assert "bind the wl28681" in (out := capsys.readouterr().out) and "battery lasts" in out
