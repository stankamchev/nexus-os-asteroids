# SPDX-License-Identifier: MIT
"""The person using the phone: their bus, their Hyprland, their notifications."""
import asyncio
import json
import os
import pwd
import socket

from .dbus import Bus


def find():
    """(uid, gid, home) of whoever has a Wayland session, or None"""
    try:
        uids = sorted(int(d) for d in os.listdir("/run/user") if d.isdigit() and int(d) >= 1000)
    except OSError:
        return None
    for uid in uids:
        if os.path.exists(f"/run/user/{uid}/bus"):
            try:
                p = pwd.getpwuid(uid)
            except KeyError:
                continue
            return p.pw_uid, p.pw_gid, p.pw_dir
    return None


class Session:
    def __init__(self, uid, gid, home):
        self.uid, self.gid, self.home = uid, gid, home
        self.run = f"/run/user/{uid}"
        self.bus, self.shown, self.connecting = None, {}, asyncio.Lock()
        self.undo = {}  # case -> the command that undoes the repair it may come from

    # Hyprland ----------------------------------------------------------------
    def _socket(self):
        try:
            found = [f"{self.run}/hypr/{d}/.socket.sock" for d in os.listdir(self.run + "/hypr")]
        except OSError:
            return None
        found = [p for p in found if os.path.exists(p)]
        return max(found, key=os.path.getmtime, default=None)

    async def hyprland(self, request):
        path = self._socket()
        if not path:
            return None
        try:
            r, w = await asyncio.wait_for(asyncio.open_unix_connection(path), 2)
            w.write(request.encode())
            await w.drain()
            out = await asyncio.wait_for(r.read(262144), 2)
            w.close()
            return out.decode("utf-8", "replace")
        except (OSError, asyncio.TimeoutError):
            return None

    async def screen(self):
        """Refresh rate and the app in front. Its window title stays private."""
        out = {"hz": None, "app": None}
        try:
            out["hz"] = round(json.loads(await self.hyprland("j/monitors") or "[]")[0]["refreshRate"])
            front = json.loads(await self.hyprland("j/activewindow") or "{}")
            out["app"], out["front"] = front.get("class") or None, front.get("pid")
            out["windows"] = [int(c["pid"]) for c in json.loads(await self.hyprland("j/clients") or "null")]
        except (ValueError, LookupError, TypeError, AttributeError):
            pass
        return out

    async def front(self):
        """Process number of the app in front, or None on the home screen."""
        try:
            return json.loads(await self.hyprland("j/activewindow") or "{}").get("pid")
        except (ValueError, AttributeError):
            return None

    async def open(self, case):
        await self.hyprland(f"dispatch hl.dsp.exec_cmd('perfguard ui --case {int(case)}')")

    # Notifications -----------------------------------------------------------
    def _signal(self, member, body):
        if member == "ActionInvoked" and body[0] in self.shown and body[1] == "undo":
            if command := self.undo.get(self.shown[body[0]]):
                asyncio.get_running_loop().create_task(self.hyprland(f"dispatch hl.dsp.exec_cmd('{command}')"))
        elif member == "ActionInvoked" and body[0] in self.shown:
            asyncio.get_running_loop().create_task(self.open(self.shown[body[0]]))
        elif member == "NotificationClosed" and body:
            self.shown.pop(body[0], None)
        elif member == "Disconnected":
            self.bus = None

    async def over(self, case, title):
        """The same notification, calmed down: it pops up no more, but tells what happened."""
        old = next((i for i, c in self.shown.items() if c == case), 0)
        if old:  # if the owner threw it away, they know
            await self.notify(case, "Solved by itself: " + title, "The problem has been gone for 30 minutes. The case is closed.", None, old)

    async def notify(self, case, title, text, urgent, replaces=0):
        """urgent: True, False, or None for a note that disturbs nobody."""
        async with self.connecting:
            if not self.bus:
                bus = Bus(self.run + "/bus", self._signal, self.uid, self.gid)
                await bus.connect()
                await bus.match("type='signal',interface='org.freedesktop.Notifications'")
                self.bus = bus
        hints = {"urgency": ("y", 0 if urgent is None else 2 if urgent else 1), "suppress-sound": ("b", not urgent), "desktop-entry": ("s", "perfguard"), "x-perfguard-case": ("i", case)}
        r = await self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                                "susssasa{sv}i", ("PERF_GUARD", replaces, "nexus-perfguard", title, text, ["default", "Open dossier", *(("undo", "UNDO THE REPAIR") if case in self.undo and urgent is not None else ())], hints, 0))
        self.shown[r[0]] = case

    async def dismiss(self, case):
        """A finished case needs no notification."""
        for i in [i for i, c in self.shown.items() if c == case]:
            self.shown.pop(i, None)
            try:
                if self.bus:
                    await self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "CloseNotification", "u", (i,))
            except (OSError, RuntimeError, asyncio.TimeoutError):
                pass  # it is gone already

    def close(self):
        if self.bus:
            self.bus.close()
            self.bus = None
