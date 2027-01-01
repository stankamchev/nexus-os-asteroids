# SPDX-License-Identifier: MIT
"""The system log, read as it is written. journalctl sleeps until something in these matches arrives."""
import asyncio
import json

CORE = "fc2e22bc6ee647b6b90729ab34a250b1"    # a program crashed
FAILED = "d9b373ed55a64feb8242e02dbe79a49c"  # a unit ended in failure
JOB = "be02cf6855d2428ba40df7e9d022f03d"     # a unit could not be started
SCREEN = r"wayland-wm@nexus\x2dhyprland.desktop.service"
STUCK = "faultguard-stuck.service"
POWER = "Power key pressed short."
MATCHES = [f"MESSAGE_ID={CORE}", f"MESSAGE_ID={FAILED}", f"MESSAGE_ID={JOB}", "+", "_TRANSPORT=kernel", *(f"PRIORITY={n}" for n in range(5)),
           "+", "_SYSTEMD_USER_UNIT=" + SCREEN,
           "+", "_SYSTEMD_UNIT=" + STUCK, "+", "_SYSTEMD_UNIT=systemd-logind.service", "MESSAGE=" + POWER]
FIELDS = ("MESSAGE", "MESSAGE_ID", "PRIORITY", "SYSLOG_FACILITY", "SYSLOG_IDENTIFIER", "UNIT", "USER_UNIT", "UNIT_RESULT", "JOB_RESULT", "_TRANSPORT", "_UID",
          "_PID", "_SYSTEMD_UNIT", "_SYSTEMD_USER_UNIT", *("COREDUMP_" + k for k in ("PID", "UID", "EXE", "COMM", "SIGNAL_NAME", "UNIT", "USER_UNIT", "CGROUP", "TIMESTAMP")))


def plain(v):
    """journalctl writes unusual text as a list of bytes, and repeated fields as a list of texts."""
    if isinstance(v, list):
        return bytes(v).decode("utf-8", "replace") if v and all(isinstance(x, int) for x in v) else plain(v[0]) if v else ""
    return "" if v is None else str(v)


def parse(line):
    try:
        e = json.loads(line)
    except ValueError:
        return None
    return {k: plain(v) for k, v in e.items()} if isinstance(e, dict) else None


def command(cursor=None):
    where = ["--after-cursor=" + cursor] if cursor else ["-b"]
    return ["journalctl", "--no-pager", "-q", "--all", "-o", "json", "--output-fields=" + ",".join(FIELDS), *where, "-n", "all", "-f", *MATCHES]


async def follow(cursor, each):
    """Calls each(entry) for everything since the cursor, then for what comes. Returns when journalctl ends."""
    p = await asyncio.create_subprocess_exec(*command(cursor), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.DEVNULL, limit=4 << 20)
    try:
        while True:
            try:
                line = await p.stdout.readline()
            except ValueError:  # one endless line is no reason to stop
                continue
            if not line:
                return
            e = parse(line)
            if e:
                await each(e)
    finally:
        if p.returncode is None:
            p.kill()
            await p.wait()
