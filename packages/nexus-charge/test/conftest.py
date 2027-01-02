# SPDX-License-Identifier: MIT
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
os.environ["TZ"] = "Europe/Berlin"
time.tzset()


@pytest.fixture
def phone(tmp_path, monkeypatch):
    from pretend import Phone
    return Phone(tmp_path, monkeypatch)
