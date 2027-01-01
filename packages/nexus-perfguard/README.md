# PERF_GUARD

Finds out what slows the phone down or drains it, writes it up, and prepares a question for an AI model.

- `perfguardd` (root, no network) measures and answers on `/run/perfguard/perfguard.sock`, one JSON object per line:
  `{"id": 1, "method": "get_snapshot", "params": {}}`. Only root and the phone's user get an answer.
- `perfguard ui` is the screen, `perfguard --help` lists the terminal commands.
- `/run/perfguard/brief` holds one line for the home screen.
- Cases: `~/.local/state/perfguard/reports/`. Ideals: `/var/lib/perfguard/baseline.json`. Sleeps: `/var/lib/perfguard/sleeps.jsonl`.

Sending is the user's act: `perfguard dispatch` runs as the user and gives claude text and no tools. It answers in
plain words. `perfguard fix` then opens the active agent (`~/.config/nexus/agent`), which does the work with its own
permission prompts. For administrator steps it calls `perfguard run 'COMMAND'`: a window shows the command, and the
owner's password allows it. When the problem is gone it calls `perfguard done N 'what solved it'`; the daemon
refuses that while its own measurements still show the problem. `perfguard check N` tests the change
with fixed rules and `perfguard undo N` puts back what the repair changed, administrator steps included (with the password). Only one repair runs at a time, also across FAULT_GUARD: a second
one says who is at work, and a command that could not run for that reason ends with 75. Finished cases leave the list but stay on disk
(`perfguard report --list --all`). A list of dangerous commands is refused outright. With another agent than claude active,
`dispatch` goes straight to `fix`, because only claude can answer with its tools switched off.

`test/all` runs every check. `test/demo.py SOCKET` is the real daemon on a made-up phone in trouble; start the
screen on it with `PERFGUARD_SOCKET=SOCKET qs -p shell/quickshell/perfguard`.

## Busy, asleep, or not in use

Memory counts against a program only while free memory is scarce. A program stopped by the kernel's freezer is shown as
asleep, and its tile stays small. The TOPOLOGY tab and `perfguard status` point out programs nobody uses: frozen for 5 minutes
and holding 300 MB or more, or using over 10% of a core behind the scenes for 10 minutes. This opens no case and sends no
notification. `perfguard stop NAME` (the STOP button) closes Android or one of the owner's own apps. It runs as the owner;
the daemon itself has no right to end a program, and system services are refused.

`perfguard fine NAME` (the IT'S FINE button) stops a program from being pointed out as unused; `--undo` takes that back.
It does not silence cases.

For 5 minutes after a repair of either guard, PERF_GUARD also looks for changes too small for its usual limits: a program that uses 25% of a core more than it ever did in the ten minutes
before, or a chip that is 8 °C hotter while nothing is going on. The first sleep of half an hour or more after a repair is compared with the ones before. Every warning that began soon after a
repair says so and offers to undo it; nothing is undone by itself.

An automatic case closes itself once its problem has been gone for 30 minutes, and its notification says so quietly. If the same
problem came and went twice within a day, the next case stays open. Cases made by hand and sleep cases never close themselves.

## While something plays

Sound coming out, or the video chip at work, for 10 seconds counts as playing, with its own limits. They come from an hour of
YouTube in Brave: 11 to 12% waiting for the processor, 42 °C and 733 mA are normal then. A video that runs hot, drains much more
or keeps the processor busy still gets a case, and so does a system service that wakes the phone behind the music.

## What used the battery

`perfguard usage [--week]`, or BY APP on the BASELINE tab. Counted only while off the cable, kept for 8 days in
`/var/lib/perfguard/usage.json`, and never sent anywhere. The sum comes from the battery's own current and charge counter.
The share of each app is an estimate: 3.1 mA for each 1% of a core and 4 mA for each 1% of the GPU at most, scaled down when
that is more than was really drawn above the idle level. What is left belongs to the screen and the phone itself.

## Stutter while scrolling

While a finger drags, and in the glide after it, the service counts the pictures drawn 20 times a second. Motion is lost in a
hole (no picture, with motion before and after it) or at half speed or less where full speed was possible, and only if something
explains it: memory, storage, the processor, the graphics or the program itself. A still screen, a resting finger, the end of a
list and a film at 30 pictures a second are no stutter. An app that loses 10% or more of at least 3 seconds of motion within a
minute gets a case, with the FPS as a fourth track. The case closes by itself only after that app scrolled smoothly again.

It reads the touchscreen for this, but asks the kernel for two things only: a finger is down, and it moved. Where it moved is
never looked at, and nothing else from the touchscreen reaches the service.

An app that never gets above half speed is not noticed this way, because the service can't tell it from a slow film.
