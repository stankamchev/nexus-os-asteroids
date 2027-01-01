import asyncio, json
from perfguard.charger import Charger, line, PORT, USB


def plug(phone, typ="SDP", uv=4960000, limit=1500000, ua=1409000, pd="no", mode="default", udc="not attached", online=1):
    for k, v in {"online": online, "usb_type": f"Unknown {'[' + typ + ']'} CDP", "voltage_now": uv, "input_current_limit": limit, "current_now": ua}.items(): phone.put(USB + k, v)
    phone.put(PORT + "-partner/supports_usb_power_delivery", pd + "\n"), phone.put(PORT + "/power_operation_mode", mode + "\n"), phone.put("/sys/class/udc/a600000.usb/state", udc + "\n")


def run(c, seconds=120, cap=50, status="Charging", t=1000):
    said = [c.sample(t + x, {"status": status, "capacity": cap}, 850000, 4030000) for x in range(0, seconds + 1, 15)]
    return [s for s in said if s]


def test_the_charger_from_the_report(phone, tmp_path):
    plug(phone); c = Charger(phone.fs, str(tmp_path / "c.json")); said = run(c)
    assert len(said) == 1 and "7 W" in said[0] and c.now["slow"] and c.now["into_w"] == 3.4
    plug(phone, online=0); c.sample(2000, {"status": "Discharging", "capacity": 55}, -1, 1); assert c.now is None
    assert "slow charger" in line(Charger(phone.fs, str(tmp_path / "c.json")).past[0])
    plug(phone); assert len(run(c, t=3000)) == 1  # the next one is told again


def test_who_is_not_told(phone):
    for how in ({"udc": "configured", "limit": 500000}, {"pd": "yes", "uv": 9000000, "limit": 2000000}, {"typ": "PD_PPS", "uv": 5000000}, {"typ": "DCP", "limit": 2400000}, {"limit": 0}):
        plug(phone, **how); c = Charger(phone.fs); assert not run(c) and not c.now["slow"], how
    plug(phone)
    for k in ({"cap": 92}, {"status": "Full"}, {"seconds": 30}): assert not run(Charger(phone.fs), **k), k


def test_a_start_at_5_volts_is_not_judged(phone):
    plug(phone); c = Charger(phone.fs); assert not run(c, seconds=30)
    plug(phone, typ="PD", pd="yes", uv=9000000, limit=3000000); assert not run(c, t=1045) and c.now["best_w"] == 27.0 and "fast" in line(c.now)


def test_nothing_known(phone): assert Charger(phone.fs, "/nowhere/x").sample(1, {}, None, None) is None


def test_the_command_shows_it(phone, monkeypatch, capsys):
    from types import SimpleNamespace
    from perfguard import cli
    plug(phone); c = Charger(phone.fs); run(c); b = {"capacity": 50, "status": "Charging", "volts": 4.0, "temp": 30, "charger": c.now}
    monkeypatch.setattr(cli, "rpc", lambda m, **k: {"battery": b} if m == "get_snapshot" else {"sleeps": [], "charges": [c.now]})
    cli.battery(SimpleNamespace(json=False)); out = capsys.readouterr().out; assert out.count("slow charger or cable: 4.96 V, up to 7.4 W") == 2
