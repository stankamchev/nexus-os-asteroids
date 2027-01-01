# SPDX-License-Identifier: MIT
"""Battery drain from qcom-battmgr. Its power_now is wrong on this phone and is never used."""
from collections import deque

DESIGN_MAH = 5000
WINDOW = 300  # seconds of history behind a rolling figure


def milliwatts(current_ua, voltage_uv):
    return abs(current_ua) * voltage_uv / 1e9


def percent_per_hour(ma, full_mah):
    return 100 * ma / full_mah if full_mah else 0.0


class Battery:
    def __init__(self, fs):
        self.fs = fs
        self.dir = self._find()
        self.full_mah = None
        self.rolling = {"active": deque(), "idle": deque()}
        self.raw = None, None
        self.history = deque(maxlen=1440)  # one point a minute, a day long
        self.last = {"present": False, "status": "Unknown", "discharging": False}

    def _find(self):
        own = "/sys/class/power_supply/qcom-battmgr-bat"
        if self.fs.read(own + "/status") is not None:
            return own
        for d in self.fs.glob("/sys/class/power_supply/*"):
            if (self.fs.read(d + "/type") or "").strip() == "Battery":
                return d
        return None

    def _full(self, charge, capacity):
        for name in ("charge_full", "charge_full_design"):
            v = self.fs.num(f"{self.dir}/{name}")
            if v:
                return v / 1000
        # asteroids has neither: the counter and the percentage give it together.
        if charge and capacity and capacity >= 50:
            self.full_mah = charge * 100 / capacity
        return self.full_mah or DESIGN_MAH

    def charge(self):
        """mAh left. asteroids answers ENODATA for charge_now and has charge_counter."""
        for name in ("charge_now", "charge_counter"):
            v = self.fs.num(f"{self.dir}/{name}")
            if v:
                return v / 1000
        return None

    def sample(self, now, mode):
        """mode: 'active' or 'idle' with the screen on, anything else with it off."""
        if not self.dir:
            return self.last
        status = (self.fs.read(self.dir + "/status") or "Unknown").strip()
        cap = self.fs.num(self.dir + "/capacity")
        uv, ua = self.fs.num(self.dir + "/voltage_now"), self.fs.num(self.dir + "/current_now")
        temp = self.fs.num(self.dir + "/temp")
        charge = self.charge()
        full = self._full(charge, cap)
        self.raw = ua, uv
        out = {"present": True, "status": status, "capacity": cap, "discharging": status == "Discharging",
               "volts": round(uv / 1e6, 3) if uv else None, "temp": temp / 10 if temp is not None else None,
               "charge_mah": round(charge) if charge else None, "full_mah": round(full),
               "ma": None, "mw": None, "pct_hr": None, "eta_h": None, "rolling": {}}
        if out["discharging"] and ua is not None and uv:
            ma = abs(ua) / 1000
            out["ma"], out["mw"] = round(ma), round(milliwatts(ua, uv))
            if mode in self.rolling:
                self.rolling[mode].append((now, ma))
        elif not out["discharging"]:
            for q in self.rolling.values():
                q.clear()
        for name, q in self.rolling.items():
            while q and q[0][0] < now - WINDOW:
                q.popleft()
            if q:
                out["rolling"][name] = round(sum(x for _, x in q) / len(q))
        rate = out["rolling"].get(mode) or out["ma"]
        if rate:
            out["pct_hr"] = round(percent_per_hour(rate, full), 1)
            left = charge if charge else full * (cap or 0) / 100
            out["eta_h"] = round(left / rate, 1)
        if not self.history or now - self.history[-1][0] >= 60:
            self.history.append((now, out["ma"] or 0, cap or 0))
        self.last = out
        return out
