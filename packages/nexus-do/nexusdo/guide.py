# SPDX-License-Identifier: MIT
"""The list for `nexus-do --actions`. The tests check that every example is understood as what it stands for."""
EXAMPLES = [
    ("toggle", "switch a setting: {toggles}", "turn on bluetooth", "включи фенера"),
    ("volume", "volume: set, up, down, tell", "set the volume to 50%", "намали звука"),
    ("brightness", "brightness: set, up, down", "brightness 40%", "увеличи яркостта"),
    ("timeout", "when the screen goes off", "screen timeout 2 minutes", "изключвай екрана след 2 минути"),
    ("alarm", "alarm, once or on some days", "set an alarm for 7:30 every weekday", "събуди ме утре в 7"),
    ("timer", "timer", "set a timer for 10 minutes", "таймер за 10 минути"),
    ("remind", "reminder at a time", "remind me to call mum at 17:30", "напомни ми след 20 минути да спра фурната"),
    ("ring", "what rings: stop, snooze", "snooze for 5 minutes", "спри алармата"),
    ("alarms", "which alarms are set, the next one, time left on the timer", "when is my next alarm", "какви аларми имам"),
    ("rest", "switch an alarm off or on", "turn off the 7:30 alarm", "изключи алармата за 7:30"),
    ("forget", "delete an alarm (asks first) or a timer", "delete the 7:30 alarm", "изтрий алармата за 7:30"),
    ("battery", "battery: percent, time left, temperature, what used it", "what used my battery today", "колко ще издържи батерията"),
    ("charge", "charging: limit 80 to 100, to 100 once, smart charging, when it is full", "limit charging to 80%", "кога ще се зареди"),
    ("open", "open an installed program", "open YouTube", "отвори YouTube"),
    ("screenshot", "screenshot", "take a screenshot", "направи скрийншот"),
    ("lock", "lock the phone", "lock the phone", "заключи телефона"),
    ("storage", "free storage", "how much storage is left", "колко място остава"),
    ("time", "time", "what time is it", "колко е часът"),
    ("date", "date", "what's the date", "коя дата е днес"),
    ("restart", "restart (asks first)", "restart the phone", "рестартирай телефона"),
    ("poweroff", "power off (asks first)", "turn off the phone", "изключи телефона"),
]


def text():
    from .phrases import TOGGLES
    lines = ["nexus-do TEXT: one simple order for the phone, in English or Bulgarian. One line of JSON comes back:",
             '  {"kind": "done" | "error", "say": ...}   {"kind": "agent", ...}: not understood, nothing was done',
             '  {"kind": "ask", "say": ..., "token": ...}: only the owner may say yes; then nexus-do --approve TOKEN (once, within 2 minutes)',
             "  Airplane mode on, mobile data off and hotspot on are asked as well.", ""]
    for _, what, en, bg in EXAMPLES:
        lines.append(f"- {what.format(toggles=' '.join(TOGGLES))}\n    \"{en}\"  |  \"{bg}\"")
    return "\n".join(lines)
