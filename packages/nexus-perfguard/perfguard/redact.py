# SPDX-License-Identifier: MIT
"""Takes everything that identifies the person or the phone out of a report."""
import os
import re

RULES = [
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "[MAC]"),
    (re.compile(r"\b(?![\w.+-]+@[\w.\\-]+\.(?:service|scope|slice|socket|target|mount|device|timer)\b)[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"(?i)\b((?:api[_-]?key|token|secret|passw(?:or)?d|psk|authorization|bearer|cookie)[\"']?\s*[=: ]\s*)(?:(?:bearer|basic|token)\s+)?[^\s\"',;]+"), r"\1[SECRET]"),
    (re.compile(r"\b(?:sk-[\w-]{8,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"), "[SECRET]"),
    (re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+@"), "[SECRET]@"),
    (re.compile(r"(?i)\b((?:e?ssid|access point)[\"']?\s*[=: ]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"), r"\1[SSID]"),
    (re.compile(r"(?i)\b((?:serial(?:no| ?number)?|imei|imsi|iccid|meid|msisdn)[\"']?\s*[=: ]+\s*)[\w-]+"), r"\1[ID]"),
    (re.compile(r"(?i)\b((?:operator|carrier)(?:[-_ ]name)?[\"']?\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\n,;]+)"), r"\1[CARRIER]"),
    (re.compile(r"(?<![\w.:])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![\w.]*\d)"), "[IP]"),
    (re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}(?![\w:])"), "[IP]"),
    (re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]{1,4}:)+(?::[0-9a-f]{1,4})+(?:/\d+)?(?![\w:])"), "[IP]"),
    (re.compile(r"(?<![\w.])\+\d[\d ()-]{6,16}\d(?!\w)"), "[PHONE]"),
    (re.compile(r"(?<![\w.:+-])0[1-9]\d{7,9}(?![\w.:-])"), "[PHONE]"),
    (re.compile(r"(?<![\w.])\d{14,20}(?![\w.])"), "[ID]"),
    (re.compile(r"/(home|run/media|media)/(?!\[)[^/\s\"':]+"), r"/\1/[USER]"),
]


class Redactor:
    """known: {exact text: replacement}, found on this phone."""

    def __init__(self, known=None):
        self.known = [(re.compile(r"(?<![A-Za-z0-9])" + re.escape(k) + r"(?![A-Za-z0-9])", re.I), v)
                      for k, v in sorted((known or {}).items(), key=lambda x: -len(x[0])) if len(k) >= 3]

    def text(self, s):
        for rx, to in self.known:
            s = rx.sub(to, s)
        for rx, to in RULES:
            s = rx.sub(to, s)
        return s

    def clean(self, x):
        if isinstance(x, str):
            return self.text(x)
        if isinstance(x, dict):
            return {k: self.clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [self.clean(v) for v in x]
        return x


def identifiers(fs):
    """This phone's own names and numbers. Kept in memory only while a report is written."""
    out = {}
    for line in (fs.read("/etc/passwd") or "").splitlines():
        f = line.split(":")
        if len(f) > 5 and f[2].isdigit() and 1000 <= int(f[2]) < 60000:
            out[f[0]] = "[USER]"
            for part in f[4].split(",")[0].split():
                if len(part) >= 4:
                    out[part] = "[USER]"
    host = (fs.read("/etc/hostname") or "").strip()
    if host and host not in ("localhost", "nexus", "archlinux", "alarm"):
        out[host] = "[HOST]"
    for p in ("/sys/devices/soc0/serial_number", "/sys/class/power_supply/qcom-battmgr-bat/serial_number"):
        v = (fs.read(p) or "").strip()
        if len(v) >= 5 and v.lower() != "unknown":
            out[v] = "[ID]"
    m = re.search(r"serialno=(\S+)", fs.read("/proc/cmdline") or "")
    if m:
        out[m[1]] = "[ID]"
    m = re.search(r"(?m)^Serial\s*:\s*(\S+)", fs.read("/proc/cpuinfo") or "")
    if m and m[1].strip("0"):
        out[m[1]] = "[ID]"
    for p in fs.glob("/etc/NetworkManager/system-connections/*") + fs.glob("/run/NetworkManager/system-connections/*"):
        text = fs.read(p) or ""
        names = re.findall(r"(?m)^(?:id|ssid|apn|network-id)=(.+)$", text) + [os.path.basename(p).removesuffix(".nmconnection")]
        for n in names:
            n = n.strip()
            # NetworkManager writes some names as byte lists: 72;111;109;101;
            if re.fullmatch(r"(\d{1,3};)+", n):
                n = bytes(int(x) % 256 for x in n.split(";") if x).decode("utf-8", "replace")
            if len(n) >= 3 and n.lower() not in ("lo", "gsm", "wifi", "usb0", "ethernet", "internet", "hotspot", "mobile", "default", "web"):
                out[n] = "[NETWORK]"
    for p in fs.glob("/sys/class/net/*/address"):
        v = (fs.read(p) or "").strip()
        if v and v != "00:00:00:00:00:00":
            out[v] = "[MAC]"
            out[v.replace(":", "")] = "[MAC]"
    return out


def modem(text):
    """Carrier, numbers and IDs from `mmcli -K`."""
    out = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if len(v) < 3 or v == "--":
            continue
        if k.endswith(("operator-name", "operator-code")):
            out[v] = "[CARRIER]"
        elif "own-numbers.value" in k:
            out[v] = "[PHONE]"
        elif k.endswith((".imei", "equipment-identifier", "device-identifier", ".imsi", ".iccid")):
            out[v] = "[ID]"
    return out
