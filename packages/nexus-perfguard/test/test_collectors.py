import pytest

from perfguard import psi, suspend
from perfguard.battery import Battery, milliwatts, percent_per_hour
from perfguard.procs import Processes, display_name, impact, level, parse_stat, unit_of
from perfguard.soc import Soc, guard


def test_psi_averages_and_live_share(phone):
    c = psi.Psi(phone.fs)
    phone.psi(cpu=3.5, totals=(1_000_000, 0, 0))
    assert c.sample(10.0)["cpu"]["some"]["live"] == 3.5  # nothing to compare with yet
    phone.psi(cpu=3.5, totals=(1_500_000, 0, 0))
    r = c.sample(12.0)
    assert r["cpu"]["some"]["avg10"] == 3.5
    assert r["cpu"]["some"]["live"] == 25.0  # 0.5 s of waiting in 2 s


def test_power_matches_the_spec_formula():
    # abs(uA) * uV / 1e12 W
    assert milliwatts(-684000, 3800000) == pytest.approx(2599.2)
    assert percent_per_hour(65, 5000) == pytest.approx(1.3)


def test_battery_survives_missing_files_and_ignores_power_now(phone):
    phone.battery(ua=-684000, uv=3800000, cap=80, counter=3736000)
    r = Battery(phone.fs).sample(0, "active")
    assert (r["ma"], r["mw"]) == (684, 2599)
    assert r["full_mah"] == 4670 and r["charge_mah"] == 3736
    assert r["pct_hr"] == 14.6 and r["eta_h"] == 5.5


def test_drain_is_only_judged_on_battery(phone):
    for status in ("Charging", "Full", "Not charging"):
        phone.battery(status=status, ua=900000)
        r = Battery(phone.fs).sample(0, "idle")
        assert r["ma"] is None and r["eta_h"] is None and not r["rolling"]


def test_rolling_drain_keeps_active_and_idle_apart(phone):
    b = Battery(phone.fs)
    for t, mode, ua in ((0, "idle", -200000), (10, "idle", -300000), (20, "active", -900000)):
        phone.battery(ua=ua)
        r = b.sample(t, mode)
    assert r["rolling"] == {"active": 900, "idle": 250}
    assert "idle" not in b.sample(400, "active")["rolling"]  # older than five minutes


def test_falls_back_to_any_battery(phone):
    import shutil
    shutil.rmtree(phone.root / "sys/class/power_supply/qcom-battmgr-bat")
    phone.put("/sys/class/power_supply/ac/type", "Mains")
    phone.put("/sys/class/power_supply/bat9/type", "Battery")
    assert Battery(phone.fs).dir.endswith("bat9")


def test_soc(phone):
    s = Soc(phone.fs)
    s.sample(0)
    phone.soc(gpu=1050, temp=60, load=(500, 1500), avail=4.2, frames=90, refresh=120, touch=50)
    r = s.sample(1)
    assert r["cpu"]["load"] == 50.0 and len(r["cpu"]["cores"]) == 8
    assert r["gpu"] == {"mhz": 1050, "max": 1050}
    assert r["ram"]["used"] == 7.0 and r["fps"] == {"drawn": 90.0, "refresh": 120} and r["touch"] == 50
    assert 36 < r["temp"]["soc"] < 40  # one hot moment is not a hot phone


def snap(phone, battery, wall, boot, mono, **state):
    phone.sleep_state(**state)
    s = suspend.snapshot(phone.fs, battery)
    return {**s, "wall": wall, "boot": boot, "mono": mono}


def test_sleep_drain_residency_and_wakeups(phone):
    b = Battery(phone.fs)
    phone.battery(counter=4000000)
    before = snap(phone, b, 0, 1000, 1000, island=0, irqs={"glink": 100}, wakeups={"qcom-battmgr": 5, "rtc": 1})
    phone.battery(counter=3900000, cap=78)
    after = snap(phone, b, 3600, 4600, 1010, island=int(19.2e6 * 1440), irqs={"glink": 900}, wakeups={"qcom-battmgr": 45, "rtc": 2})
    r = suspend.analyse(before, after)
    assert r["ma"] == 100.0 and r["error_ma"] == 10.0 and r["mw"] == 385 and r["pct_hr"] == 2.0
    assert r["asleep"] == 3590 and r["residency"]["adsp_island"]["pct"] == 40.0
    assert r["wakeups"][0] == ["qcom-battmgr", 40, 120] and r["irqs"][0] == ["glink (10)", 800]


def test_short_naps_join_into_one_night(phone):
    b, t = Battery(phone.fs), suspend.SleepTracker()
    phone.battery(counter=4000000)
    t.sleep(snap(phone, b, 0, 0, 0))
    assert t.wake(snap(phone, b, 200, 200, 1)) is None  # under five minutes
    t.sleep(snap(phone, b, 230, 230, 31))
    phone.battery(counter=3980000)
    r = t.wake(snap(phone, b, 720, 720, 32))
    assert r["seconds"] == 720 and r["asleep"] == 688 and r["ma"] == 100.0
    t.sleep(snap(phone, b, 9000, 9000, 9000))  # much later: a new one
    assert t.wake(snap(phone, b, 9400, 9400, 9001))["seconds"] == 400


def test_charging_during_sleep_is_not_drain(phone):
    b = Battery(phone.fs)
    before = snap(phone, b, 0, 0, 0)
    phone.battery(status="Charging", counter=4100000)
    assert suspend.analyse(before, snap(phone, b, 600, 600, 1))["ma"] is None


def test_stat_with_odd_names():
    assert parse_stat("7 (a) b (c) S 3 1 1 0 -1 0 1 0 9 0 20 5 0 0 20 0 4 0 77 1 300 0")[:8] == ("a) b (c", "S", 3, 9, 25, 4, 77, 300)


@pytest.mark.parametrize("path,unit", [
    ("0::/lxc.payload.waydroid/system.slice", "waydroid.slice"),
    ("0::/system.slice/ModemManager.service\n", "ModemManager.service"),
    ("0::/user.slice/user-1000.slice/user@1000.service/session.slice/wayland-wm@nexus\\x2dhyprland.desktop.service", "wayland-wm@nexus-hyprland.desktop.service"),
    ("0::/user.slice/user-1000.slice/user@1000.service/init.scope", "init.scope"), ("0::/", "kernel"),
])
def test_units(path, unit):
    assert unit_of(path) == unit


def test_scripts_go_by_their_own_name():
    assert display_name("python3", "/usr/bin/python3\0-I\0/usr/bin/nexus-osk\0run") == "nexus-osk"
    assert display_name("qs", "qs\0-p\0/usr/share/voxtype/quickshell") == "voxtype-ui"
    assert display_name("quickshell", "quickshell\0-n\0-p\0/usr/share/nexus/shell") == "nexus-ui"
    assert display_name("bash", "bash\0-c\0secret stuff") == "bash"
    assert display_name("hexagonrpcd", "/usr/bin/hexagonrpcd") == "hexagonrpcd"
    assert display_name("kworker/0:1", "") == "kworker/0:1"


WM = "/user.slice/user-1000.slice/user@1000.service/session.slice/wayland-wm@nexus.service"


def busy_phone(phone, ticks, runs, wbytes):
    phone.proc(2, "kthreadd", ppid=0, cgroup="/")
    phone.proc(9, "kworker/0:1", ppid=2, cgroup="/", cmd=[])
    phone.proc(100, "Hyprland", ppid=50, cgroup=WM)
    phone.proc(200, "brave", ppid=100, cgroup=WM, ticks=ticks, runs={200: runs, 201: runs}, wbytes=wbytes)
    phone.proc(210, "brave", ppid=200, cgroup=WM, ticks=ticks)
    phone.proc(300, "rmtfs", cgroup="/system.slice/nexus-asteroids-rmtfs.service")
    phone.proc(4182, "surfaceflinger", ppid=300, cgroup="/lxc.payload.waydroid", ticks=ticks // 10)


def test_every_process_is_tracked_and_blamed(phone):
    p = Processes(phone.fs, hz=100)
    busy_phone(phone, 0, 0, 0)
    p.sweep(0)
    busy_phone(phone, 100, 100, 0)
    p.sweep(2)
    busy_phone(phone, 300, 1100, 10 << 20)
    p.sweep(4)
    assert len(p.table) == 7
    brave = p.table[200]
    assert brave.cpu == 100.0 and brave.wake == 1000.0 and brave.io == 5.0
    g = {x["name"]: x for x in p.groups(drain_ma=420)}
    assert g["brave"]["pids"] == 2 and g["brave"]["cpu"] == 200.0 and not g["brave"]["critical"]
    assert g["brave"]["level"] == "IMPACT: HIGH" and p.groups()[0]["name"] == "brave"
    assert g["brave"]["ma"] == 400 and g["waydroid"]["ma"] == 20
    assert g["Hyprland"]["critical"] and g["nexus-asteroids-rmtfs"]["critical"] and g["kernel"]["pids"] == 2
    assert [r["pid"] for r in p.listing(query="surface")] == [4182]
    d = p.detail(200)
    assert d["wchan"] == "do_epoll_wait" and d["wake_s"] == 1000
    for f in (phone.root / "proc/210").rglob("*"):
        f.is_file() and f.write_text("")
    p.sweep(6)
    assert 210 not in p.table


def test_memory_weighs_only_when_it_is_scarce(phone):
    phone.proc(60, "big", cgroup="/system.slice/big.service", rss=1 << 20)  # 4 GB
    p = Processes(phone.fs)
    p.sweep(0)
    assert p.groups()[0]["impact"] == 20
    p.tight = 0.0
    assert p.groups()[0]["impact"] == 0 and p.listing()[0]["impact"] == 0


def test_impact_is_fixed_and_ordered():
    assert impact() == 0 and level(impact()) == "OK"
    assert level(impact(cpu=60)) == "WARN" and level(impact(cpu=100, wake=500)) == "IMPACT: HIGH"
    assert impact(cpu=800, io=99, wake=9999) == 100.0


def test_guard_and_stall_per_app(phone):
    phone.put("/proc/cmdline", "x androidboot.slot_suffix=_b y")
    for i, (n, ro) in enumerate((("modemst1", 1), ("modemst2", 1), ("fsg", 1), ("fsc", 0), ("userdata", 0))):
        phone.put(f"/sys/class/block/sda{i}/uevent", f"DEVTYPE=partition\nPARTNAME={n}\n"), phone.put(f"/sys/class/block/sda{i}/ro", ro)
    assert guard(phone.fs) == {"slot": "B", "nv": 4, "nv_ro": 3}
    p = Processes(phone.fs)
    phone.proc(5, "app", cgroup="/system.slice/app.service")
    phone.put("/sys/fs/cgroup/system.slice/app.service/io.pressure", "some avg10=18.40 avg60=0.00 avg300=0.00 total=1\n")
    p.sweep(0)
    assert p.stall(5) == 18.4 and p.stall(6) is None


def test_shared_memory_counts_once_and_android_can_be_slowed(phone):
    phone.proc(50, "init", cgroup="/lxc.payload.waydroid", rss=900)
    phone.put("/proc/50/statm", "9999 900 800 1 0 1 0")
    p = Processes(phone.fs)
    p.sweep(0)
    assert p.table[50].rss == 100 * 4096 and not p.groups()[0]["critical"]
