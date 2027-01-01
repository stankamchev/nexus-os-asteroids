"""trial.py as a program of its own, on a made-up phone: pretend.py FOLDER run 3 COMMAND. So that its window can really be closed."""
import os
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from nexuscheck import health, phone, repair, trial  # noqa: E402

base = sys.argv[1]
real = subprocess.call
subprocess.call = lambda c, **k: 0 if c[0] == "systemctl" else real(c, **k)
repair.ROOT, repair.SYSTEM, repair.packages = base + "/root", [base + "/set"], lambda: {}
trial.LOCK, trial.DB = base + "/lock", base + "/db.lck"
phone.look = lambda: {"always": {}, "before": {}, "failed": []}
health.alive = lambda: {"hyprland"}
health.mend = health.tell = lambda *a: None
health.sleep = lambda s: time.sleep(s / 50)
trial.arm = lambda folder: bool(subprocess.Popen([sys.executable, __file__, base, "watch", folder], start_new_session=True, stdin=subprocess.DEVNULL, stdout=open(base + "/watch.log", "w"), stderr=subprocess.STDOUT))
os.umask = lambda m: 0
sys.exit(trial.as_root(sys.argv[2:]))
