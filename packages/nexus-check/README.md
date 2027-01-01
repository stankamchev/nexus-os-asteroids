# nexus-check

Tests every change on Nexus-OS with fixed rules. No AI decides here whether something is good.

## What it looks at

| | |
|---|---|
| Files | Does the program that reads it understand it: Lua, QML, Python, shell, systemd units, udev, PipeWire, sudo, PAM, pacman, fstab, sysctl, JSON, TOML, XML, launchers |
| Rules | No writable modem partitions, no `rmtfs -P`, graphics limit at most 1050 MHz, sleep stays `freeze`, no `FD_MESA_DEBUG=gmem` for everything, no password login over ssh, no administrator rights without a password (`nexuscheck/rules.py`) |
| Protected files | The storage guard, sleep settings, switched-off services and the guards themselves can't be changed or covered by a repair |
| The phone | Is everything above still true, and did a service, the sound, the screen or the shell fail since the change |

A tool that is missing gives a note, never a pass.

## Commands

- `nexus-check files PATH...`, `nexus-check package FILE...`, `nexus-check phone [--save FILE | --against FILE]`: exit code 1 if there is a problem.
- `nexus-check as-root run CASE COMMAND [PATH...]`, `undo CASE`, `try COMMAND`: what the password window of the guards starts. It copies `/etc`, `/usr/local` and the package list,
  runs the command and checks what changed. A bad change is put back at once and the exit code is 65. CASE is `12` for FAULT_GUARD and `p12` for PERF_GUARD.
- `nexus-check as-root watch FOLDER`, `recover` and `nexus-check guard FOLDER` are started by the program itself, see below.
- `nexus-notes find WORDS`, `show NAME`, `list`: searches the owner's own notes in `~/.local/share/nexus/notes` by words.

Who uses it: PERF_GUARD and FAULT_GUARD for every repair, and `nexus-update add` for every package.

## The screen decides too

A change can follow every rule and still leave a black or frozen screen. So after the rules, Hyprland and the Nexus screens have to answer three times in a row within 30 seconds.
If they don't, everything is put back, and the Nexus screens are started again if only they hang. Hyprland is never restarted, because that closes every app.

- **The window may die with the screen.** Before the command runs, a mark is written to the storage and a second service is started. If the window ends before the test is over, for whatever reason,
  that service puts the change back. Closing the window early does the same.
- **After a crash or a forced restart** `nexus-check-recover.service` puts back what was still on trial, before the screen starts.
- **The owner's own settings** are not changed through that window. While a repair is open, `nexus-check guard` looks at their dates every 5 seconds. After a change it asks the screen until it has answered
  for a minute; if the screen is silent for 30 seconds, the settings go back and the repair stays open for another try.
- What did not answer before the change is not blamed on it. Without a session nothing is judged by the screen. A dark or locked screen is fine.
- One change at a time: a lock on `/run/nexus-check.lock` lasts until the test is over. Anybody else gets exit code 75 and nothing is run.

## Afterwards: a question, no automatic undo

Slower, hotter or a new crash may come from a repair, or from a video that was opened a minute later. So nothing is undone by itself. `nexuscheck/after.py` tells the guards which repair came just before
a problem (5 minutes at most), and their warning then has a button UNDO THE REPAIR. It is looked up only when there is a warning.

## What it can't catch

- Damage that shows only after the next start of the phone. What shows up later than 30 seconds is a question to the owner, not an automatic undo.
- What a command did elsewhere: a file outside those folders that was not named, a value written to `/sys`, a service it started or stopped. Settings and packages are put back, nothing else.
- If Hyprland crashes because of the owner's own settings and takes the whole session along, the guard ends with it. `faultguard undo N` or `perfguard undo N` still works.

## Notes

The notes are not part of this package. `tools/send-notes FOLDER USER@PHONE` copies them from the computer and refuses if one holds a number, address or password.
The places that fit a case best (at most 5,000 characters) join the question to the AI, so they go to the owner's AI account with it.

Tests: `test/all` (pytest needed, no phone).
