import os

import pytest

from phone import Phone


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    """Nothing a test writes may land in the real home."""
    for k in ("XDG_STATE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def phone(tmp_path):
    p = Phone(tmp_path / "root")
    os.makedirs(p.root / "proc")
    p.psi(), p.battery(), p.soc()
    return p
