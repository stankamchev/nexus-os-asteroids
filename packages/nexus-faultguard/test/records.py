"""Log entries as the phone really writes them, with made-up names and numbers."""
import time

from faultguard.journal import CORE, FAILED, JOB, SCREEN


def at(t):
    return {"__REALTIME_TIMESTAMP": str(int(t * 1e6)), "__CURSOR": f"s=1;t={t}"}


def core(exe="/usr/bin/demo", sig="SIGSEGV", t=None, unit="", user="app-demo-4711.scope", group="/user.slice/user-1000.slice", trace=None, pid=4711):
    t = t or time.time()
    trace = trace if trace is not None else [("raise", "libc.so.6"), ("abort", "libc.so.6"), ("draw_frame", "demo"), ("main", "demo")]
    text = f"Process {pid} ({exe.rsplit('/')[-1]}) of user 1000 dumped core.\n\nStack trace of thread {pid}:\n" + "\n".join(
        f"#{i}  0x0000ffff8{i:07x} {f} ({lib} + 0x1{i})" for i, (f, lib) in enumerate(trace))
    return {**at(t), "MESSAGE_ID": CORE, "PRIORITY": "2", "MESSAGE": text, "COREDUMP_EXE": exe, "COREDUMP_COMM": exe.rsplit("/")[-1][:15], "COREDUMP_SIGNAL_NAME": sig,
            "COREDUMP_PID": str(pid), "COREDUMP_UNIT": unit or "user@1000.service", "COREDUMP_USER_UNIT": user, "COREDUMP_CGROUP": group, "COREDUMP_TIMESTAMP": str(int(t * 1e6))}


def android(name="surfaceflinger", t=None):
    return core(f"/system/bin/{name}", "SIGABRT", t, "waydroid-container.service", "", "/lxc.payload.waydroid", [("n/a", "n/a")] * 4)


def unit(name="imsd.service", result="exit-code", t=None, user=False, uid="1"):
    return {**at(t or time.time()), "MESSAGE_ID": FAILED, "PRIORITY": "4", "_UID": uid, "USER_UNIT" if user else "UNIT": name, "UNIT_RESULT": result,
            "MESSAGE": f"{name}: Failed with result '{result}'."}


def job(name="wireplumber.service", result="dependency", uid="0", user=True, t=None):
    return {**at(t or time.time()), "MESSAGE_ID": JOB, "PRIORITY": "4", "_UID": uid, "USER_UNIT" if user else "UNIT": name, "JOB_RESULT": result, "MESSAGE": f"Dependency failed for {name}."}


def kernel(text, facility="0", priority="3", t=None):
    return {**at(t or time.time()), "_TRANSPORT": "kernel", "SYSLOG_FACILITY": facility, "PRIORITY": priority, "MESSAGE": text}


def screen(text, t=None):
    return {**at(t or time.time()), "_SYSTEMD_USER_UNIT": SCREEN, "PRIORITY": "6", "MESSAGE": text}
