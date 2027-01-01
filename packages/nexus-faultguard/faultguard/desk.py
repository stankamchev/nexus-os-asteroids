# SPDX-License-Identifier: MIT
"""The owner's session: their notifications, their services, their Hyprland."""
import asyncio
import json
import os

from perfguard.dbus import Bus
from perfguard.session import Session

SD = "org.freedesktop.systemd1"
NOTE = "org.freedesktop.Notifications"


async def unit_state(bus, unit):
    """active, inactive, failed..."""
    path = (await bus.call(SD, "/org/freedesktop/systemd1", SD + ".Manager", "LoadUnit", "s", (unit,)))[0]
    return (await bus.call(SD, path, "org.freedesktop.DBus.Properties", "Get", "ss", (SD + ".Unit", "ActiveState")))[0]


async def services(bus):
    """[(name, active, sub, description)]"""
    rows = (await bus.call(SD, "/org/freedesktop/systemd1", SD + ".Manager", "ListUnits"))[0]
    return [(r[0], r[3], r[4], r[1]) for r in rows if r[0].endswith(".service") or r[3] == "failed"]


class Desk(Session):
    async def connect(self):
        async with self.connecting:
            if not self.bus:
                bus = Bus(self.run + "/bus", self._signal, self.uid, self.gid)
                await bus.connect()
                await bus.match(f"type='signal',interface='{NOTE}'")
                self.bus = bus
        return self.bus

    def _signal(self, member, body):
        if member == "ActionInvoked" and body[0] in self.shown and body[1] == "fix":
            asyncio.get_running_loop().create_task(self.start(body[1], self.shown[body[0]]))
        else:
            super()._signal(member, body)

    async def start(self, what, case):
        """Run our own command in the owner's session."""
        return await self.hyprland(f"dispatch hl.dsp.exec_cmd('faultguard {what} {int(case)}')")

    async def open(self, case):
        await self.hyprland(f"dispatch hl.dsp.exec_cmd('faultguard ui --case {int(case)}')")

    def shown_as(self, case):
        return next((i for i, c in self.shown.items() if c == case), 0)

    async def notify(self, case, title, text, urgent, replaces=0):
        """urgent: True, False, or None for a note that disturbs nobody."""
        bus = await self.connect()
        hints = {"urgency": ("y", 0 if urgent is None else 2 if urgent else 1), "suppress-sound": ("b", not urgent), "desktop-entry": ("s", "nexus-faultguard"), "x-faultguard-case": ("i", case)}
        r = await bus.call(NOTE, "/org/freedesktop/Notifications", NOTE, "Notify", "susssasa{sv}i",
                           ("FAULT_GUARD", replaces, "nexus-faultguard", title, text, ["default", "Open the case", *(() if urgent is None else ("fix", "FIX IT FOR ME")), *(("undo", "UNDO THE REPAIR") if case in self.undo and urgent is not None else ())], hints, 0))
        self.shown[r[0]] = case

    async def over(self, case, title, text):
        if old := self.shown_as(case):  # if the owner threw it away, they know
            await self.notify(case, title, text, None, old)

    async def config_errors(self):
        """What Hyprland says about its settings: a list, or None if it does not answer."""
        text = await self.hyprland("j/configerrors")
        try:
            return [x for x in json.loads(text) if isinstance(x, str) and x.strip()] if text else None
        except (ValueError, TypeError):
            return None

    async def reloads(self, each):
        """Calls each() whenever Hyprland has read its settings. Returns when Hyprland is gone."""
        path = self._socket()
        if not path:
            return
        r, w = await asyncio.open_unix_connection(os.path.dirname(path) + "/.socket2.sock", limit=1 << 20)
        try:
            await each()
            while line := await r.readline():
                if line.startswith(b"configreloaded>>"):
                    await each()
        finally:
            w.close()
