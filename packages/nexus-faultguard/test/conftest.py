import os
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), os.environ.get("PERFGUARD_SRC") or str(HERE.parent.parent / "nexus-perfguard"), "/usr/lib/nexus-perfguard",
                os.environ.get("NEXUSCHECK_SRC") or str(HERE.parent.parent / "nexus-check"), "/usr/lib/nexus-check"]


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    """Nothing a test writes may land in the real home."""
    for k in ("XDG_STATE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    from nexuscheck import phone
    monkeypatch.setattr(phone, "look", lambda: {"always": {}, "before": {}, "failed": []})  # this computer is not the phone
