# nexus-faultguard

FAULT_GUARD notices when something on the phone breaks, files it as a case, tells the owner and keeps a report.
Speed, heat and battery are PERF_GUARD's work; this is about software that fails.

## What it catches

| Layer | What | From |
|---|---|---|
| KERNEL | oops, lockups, crashed helper processors, Wi-Fi, graphics and storage errors, wrong modules | kernel log |
| SYSTEMD | services that fail, hang or can't start, of the system and of the owner | journal |
| COREDUMPS | crashed programs; those inside Waydroid are marked as Android | systemd-coredump |
| HYPR | errors in the Hyprland settings and in Nexus' own screens; a stuck screen | Hyprland, journal, a check after each press of the power button |
| PACKAGES | no modules for the running kernel, missing libraries, damaged files after an update | a check after each update |

The same fault is one case with a counter. Five times in a minute is a crash loop and rings once more.
A service case closes when the service has run for 30 minutes, a crash when it stayed away for a day, a package case when the check is clean.

## Parts

- `faultguardd`: a system service that sleeps in `journalctl -f`. No network, no writes except the owner's reports. It repairs nothing itself.
- `faultguard-stuck`: runs once after a press of the power button. If Hyprland or the Nexus screens stay silent for 12 seconds, it saves where they hang in `/var/lib/faultguard/stuck`
  (root only, the last 10). Stuck Nexus screens are started again; a stuck Hyprland is left alone, because restarting it closes every app.
- `faultguard`: `status`, `watch`, `crashes`, `show`, `modules`, `prompt`, `dispatch`, `fix`, `repeat`, `undo`, `rules`, `forget`, `auto`, `check`, `done`, `sync`, `harmless`, `audit`, `ui`; for agents also `keep` and `run`.
- Four screens, in `shell/quickshell/faultguard`.
- Reports: `~/Documents/FaultGuard/reports`, data: `~/.local/state/faultguard`. Names, numbers, addresses and secrets are removed before anything is written.

## Repairs

`faultguard fix N` copies the owner's settings and opens the active agent with the case. The agent says what it wants to change and waits for a yes.
Administrator steps go through `faultguard run N 'COMMAND'`: a window shows the exact command, the password allows it, and `/etc`, `/usr/local` and the
package list are copied first. Fixed rules ([nexus-check](../nexus-check)) look at the result and put it back at once if it breaks one; `faultguard done N` is refused
until the repair passes them. Full updates, restarts, boot slots, disks and modem partitions are refused. `faultguard undo N` puts back what the repair
changed, except files that somebody changed again since. Explaining a case (`dispatch`) sends text to a model that has no tools,
with the places from the owner's own notes that fit the case.

Only one repair runs at a time, whichever guard asks: a second one says who is at work and brings that window forward. Commands that could not run for this reason end with 75.
A repair whose window was closed gives its turn back and can still be undone.

A new fault within 5 minutes of a repair, by either guard, says so and has a button UNDO THE REPAIR. It may be chance, so the owner decides.

What solved a fault is remembered. If the same fault returns because the change was taken back, `faultguard fix N` shows what it was and asks; `faultguard repeat N` then does it again without an AI; administrator
steps still need the password. It is not offered when the change is still in place, when the file was changed by somebody else, or more than three times a day.

`faultguard auto on` lets the AI explain new faults by itself, at most five a day. It is off by default, because each report goes to the owner's AI account,
and it never changes anything.

It uses PERF_GUARD's library for removing private data, D-Bus and sending, so that package must be installed.

Tests: `test/all` (pytest and quickshell needed, no phone).
