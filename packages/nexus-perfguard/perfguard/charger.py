# SPDX-License-Identifier: MIT
"""What the thing at the USB port gives. A slow charger or cable looks like a broken phone, so it is measured and named."""
import json
import os
import re
import time

USB, PORT = "/sys/class/power_supply/qcom-battmgr-usb/", "/sys/class/typec/port0"
SETTLE = 45      # seconds until the phone and the charger have agreed on what to use
SLOW_W = 10.0    # 5 V and 1.5 or 2 A: charging without any fast charging
KEEP = 20


def minutes(s):
    return f"{s / 3600:.1f} h" if s >= 5400 else f"{round(s / 60)} min"


class Charger:
    def __init__(self, fs, path=None):
        self.fs, self.path = fs, path
        self.now, self.said = None, False
        try:
            with open(path) as f:
                self.past = json.load(f)[-KEEP:]
        except (OSError, TypeError, ValueError):
            self.past = []

    def read(self):
        """{'computer', 'pd', 'type', 'volts', 'limit', 'amps', 'offer'} or None with nothing plugged in."""
        if self.fs.num(USB + "online") != 1:
            return None
        m = re.search(r"\[(\w+)\]", self.fs.read(USB + "usb_type") or "")
        uv, limit, ua = (self.fs.num(USB + n) or 0 for n in ("voltage_now", "input_current_limit", "current_now"))
        pd = (self.fs.read(PORT + "-partner/supports_usb_power_delivery") or "").strip() == "yes" \
            or (self.fs.read(PORT + "/power_operation_mode") or "").strip() == "usb_power_delivery" or bool(m and m[1].startswith("PD"))
        return {"computer": any((self.fs.read(u) or "").strip() == "configured" for u in self.fs.glob("/sys/class/udc/*/state")), "pd": pd, "type": m[1] if m else "",
                "volts": round(uv / 1e6, 2), "limit": round(limit / 1e6, 2), "amps": round(ua / 1e6, 2), "offer": round(uv * limit / 1e12, 1)}

    def sample(self, now, bat, ua, uv):
        """now: seconds that go on during sleep. Returns text to show once per charger, or None."""
        r = self.read()
        if r is None:
            if self.now:
                self.close()
            return None
        cap = bat.get("capacity")
        if self.now is None or now < self.now["since"]:
            self.now, self.said = {"since": now, "start": round(time.time()), "from": cap, "into_w": 0.0, "best_w": 0.0, **r}, False
        n = self.now
        r["computer"], r["pd"] = r["computer"] or n["computer"], r["pd"] or n["pd"]
        n.update(r, seconds=round(now - n["since"]), to=cap)
        n["best_w"] = max(n["best_w"], r["offer"])
        if bat.get("status") == "Charging" and ua and uv:
            n["now_w"] = round(ua * uv / 1e12, 1)
            n["into_w"] = max(n["into_w"], n["now_w"])
        else:
            n["now_w"] = 0.0
        n["slow"] = n["seconds"] >= SETTLE and not n["computer"] and not n["pd"] and 0 < n["best_w"] < SLOW_W
        # Near the end every battery charges slowly, and then the charger does not matter.
        if n["slow"] and not self.said and bat.get("status") == "Charging" and (cap or 0) < 80:
            self.said = True
            return f"It gives at most {n['best_w']:.0f} W, without fast charging. Try a USB-C charger with a USB-C to USB-C cable."
        return None

    def close(self):
        n, self.now = self.now, None
        if n.get("seconds", 0) < SETTLE:
            return
        self.past = (self.past + [n])[-KEEP:]
        if self.path:
            try:
                with open(self.path + ".new", "w") as f:
                    json.dump(self.past, f)
                os.replace(self.path + ".new", self.path)
            except OSError:
                pass


def line(n):
    """One charge in words."""
    what = "computer" if n["computer"] else "fast charger (USB PD)" if n["pd"] else "slow charger or cable" if n.get("slow") else "charger"
    return f"{what}: {n['volts']:g} V, up to {n['best_w']:g} W, battery got up to {n['into_w']:g} W; {n['from']} to {n['to']} % in {minutes(n.get('seconds', 0))}"
