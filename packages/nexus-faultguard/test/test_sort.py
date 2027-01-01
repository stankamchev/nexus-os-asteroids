import json

import pytest
import records as r
from faultguard import journal, sort


def test_crash():
    f = sort.classify(r.core())
    assert (f["layer"], f["name"], f["code"], f["severity"], f["frame"]) == ("COREDUMPS", "demo", "SIGSEGV", "ERR", "draw_frame in demo")
    assert f["unit"] == "app-demo-N.scope" and f["journal"] == "app-demo-4711.scope" and not f["android"]


def test_same_crash_same_fingerprint():
    assert sort.classify(r.core(pid=1, user="app-demo-1111.scope"))["fp"] == sort.classify(r.core(pid=2, user="app-demo-2222.scope"))["fp"]
    assert sort.classify(r.core())["fp"] != sort.classify(r.core(trace=[("other", "demo")]))["fp"]
    assert sort.classify(r.core())["fp"] != sort.classify(r.core(sig="SIGABRT"))["fp"]


def test_android_is_not_arch():
    f = sort.classify(r.android())
    assert f["android"] and f["unit"] == "waydroid" and f["severity"] == "ERR" and f["frame"] == ""


def test_important_program():
    assert sort.classify(r.core("/usr/bin/Hyprland"))["severity"] == "CRIT"
    assert sort.classify(r.core("/usr/bin/Hyprland", user="session-9.scope"))["severity"] == "ERR"  # somebody tried it in a terminal


def test_units():
    f = sort.classify(r.unit("colord.service"))
    assert (f["layer"], f["name"], f["severity"], f["title"]) == ("SYSTEMD", "colord.service", "ERR", "colord ended with an error")
    assert sort.classify(r.unit("imsd.service"))["severity"] == "CRIT"  # no calls without it
    assert sort.classify(r.unit("colord.service", "start-limit-hit"))["severity"] == "CRIT"
    assert sort.classify(r.unit(result="core-dump")) is None  # the crash has its own case
    assert sort.classify(r.job(result="failed")) is None
    assert sort.classify(r.unit("run-u123.service"))["fp"] == sort.classify(r.unit("run-u999.service"))["fp"]


def test_only_the_owners_session():
    assert sort.classify(r.job(uid="0"), 1000) is None
    assert sort.classify(r.job(uid="1000"), 1000)["user"]
    assert sort.classify(r.job("x.service", user=False), 1000)


@pytest.mark.parametrize("text,code,sev", [
    ("Internal error: Oops: 0000000096000004 [#1] SMP", "oops", "CRIT"), ("BUG: scheduling while atomic: swapper/0/0", "bug", "CRIT"),
    ("Kernel panic - not syncing: Fatal exception", "panic", "CRIT"), ("rcu: INFO: rcu_preempt detected stalls on CPUs/tasks:", "lockup", "CRIT"),
    ("INFO: task kworker/3:1:88 blocked for more than 122 seconds.", "hung", "ERR"), ("remoteproc remoteproc1: crash detected in 3700000.remoteproc: type fatal error", "coprocessor", "CRIT"),
    ("ath11k_pci 0000:01:00.0: firmware crashed: MHI_CB_EE_RDDM", "wifi", "ERR"), ("msm_dpu ae01000.display-controller: [drm:hangcheck_handler] *ERROR* 43050c01: hangcheck detected gpu lockup rb 0!", "graphics", "ERR"),
    ("EXT4-fs error (device sda18): ext4_lookup:1785: inode #2", "filesystem", "CRIT"), ("nothing_led: module verification failed: signature and/or required key missing", "module", "ERR"),
    ("foo: disagrees about version of symbol module_layout", "module", "ERR")])
def test_kernel_faults(text, code, sev):
    f = sort.classify(r.kernel(text))
    assert (f["code"], f["severity"]) == (code, sev)


@pytest.mark.parametrize("text", [
    "adreno-gmu 3d6a000.gmu: [drm:a6xx_gmu_set_oob] delay in fenced register write (0x1f1)", "qnoc-milos 1500000.interconnect: invalid resource",
    "w-sdw 0-0217: Parity error detected", "Bluetooth: hci0: unexpected event for opcode 0xfc00", "qcom-apm gprsvc: CMD timeout for [1001021] opcode",
    "usb 1-1: new high-speed USB device", "EXT4-fs (sda18): mounted filesystem"])
def test_harmless_kernel_lines(text):
    assert sort.classify(r.kernel(text)) is None


def test_android_in_the_kernel_log():
    assert sort.classify(r.kernel("init: Kernel panic is only a word here", facility="1")) is None


def test_screens():
    f = sort.classify(r.screen("\x1b[33m  WARN\x1b[0m scene: @Home.qml[58:-1]: TypeError: Cannot read property 'x' of null"))
    assert (f["layer"], f["name"], f["code"]) == ("HYPR", "Home.qml", "qml")
    assert sort.classify(r.screen(" ERROR: Failed to load configuration"))["severity"] == "CRIT"
    assert sort.classify(r.screen("> Warning: Could not resolve keysym XF86CameraAccessEnable")) is None


def test_log_lines():
    long = list("Process 1 (x) dumped core \u00e9".encode())
    assert journal.parse(json.dumps({"MESSAGE": long, "A": None, "B": ["x", "y"]})) == {"MESSAGE": "Process 1 (x) dumped core \u00e9", "A": "", "B": "x"}
    assert journal.parse("{half") is None and journal.parse("[]") is None
    assert "-b" in journal.command() and "--after-cursor=abc" in journal.command("abc")


def test_only_the_crashed_thread():
    e = r.core("/usr/lib/chromium/chromium", "SIGTRAP", trace=[("n/a", "/usr/lib/chromium/chromium")])
    e["MESSAGE"] += "\n\nStack trace of thread 9:\n#0  0x0000ffffb7a6c564 syscall (/usr/lib/libc.so.6 + 0xec564)\n#1  0x0000ffffba012874 g_cond_wait (/usr/lib/libglib-2.0.so.0.9000.3 + 0xa2874)"
    f = sort.classify(e)
    assert f["frame"] == "chromium at 0x10" and len(f["text"]) == 2


def test_warnings_while_starting_are_noise():
    assert sort.classify(r.kernel("WARNING: drivers/clk/qcom/clk-rcg2.c:136 at update_config+0xd4/0xe8, CPU#4: swapper/0/1")) is None


def test_a_login_while_the_phone_falls_asleep():
    """Seen on 1 January 2027: one refused login made four cases."""
    quiet = [r.job("user-0.slice", "frozen", user=False), r.job("user-1000.slice", "frozen", user=False), r.job("user-runtime-dir@0.service", user=False),
             r.job("user@0.service", user=False), r.job("session-294.scope", user=False)]
    assert [sort.classify(x) for x in quiet] == [None] * 5
    for name in ("user@1000.service", "user-runtime-dir@1000.service", "imsd.service"):
        assert sort.classify(r.job(name, user=False))["unit"] == name
