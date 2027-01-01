import os, sys, pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from files import ops

@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"; h.mkdir()
    monkeypatch.setattr(ops, "HOME", str(h)); monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    return h
