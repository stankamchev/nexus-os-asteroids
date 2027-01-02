# nexus-alarm

Alarms, timers and reminders. They wake the phone from its sleep by themselves.

```
nexus-alarm add 07:00 --days mon,tue,wed,thu,fri --name Work
nexus-alarm timer 600 --name Tea
nexus-alarm remind "Call the doctor" --at "2027-02-01 10:00"
nexus-alarm list [--json] | remove ID | on ID | off ID | snooze [MINUTES] | stop
```

- `/run/nexus-alarm/next.json`: `{"alarm": unix seconds or null, "any": unix seconds or null}`.
- `/run/nexus-alarm/ringing.json` is there while something rings: `{"id", "kind", "name", "at"}`. `at` is when
  it had to ring this time, so it is another one after a snooze. Two at the same minute ring together: one `stop` or
  `snooze` is for both, and `name` holds both names.
- The list is in `/var/lib/nexus-alarm/state.json`.

## How it works

One system service holds the list, the kernel's wake-up timer (`CLOCK_REALTIME_ALARM`) and the sound. It is a system service
so that an alarm also rings when nobody has logged in after a restart. It is one program and not a systemd timer that starts
another one, because then nothing has to start at the decisive moment, and a clock set by the network, a new time zone and a
changed list are all handled in one place. It waits without using the processor. With nothing set it ends, and the socket
starts it again. Sound, vibration and notifications run as the phone's user. The service answers only that user (uid 1000)
and root.

It wakes up 20 seconds early and holds off the sleep. Besides giving the sound time to get ready, this closes a gap: a timer
that runs out while the phone is just falling asleep would otherwise be noticed only at the next wake-up. So there are two.

- **Ringing** rises from very quiet to full within a minute, through the phone's own speaker, also with headphones
  connected. Other sound is muted meanwhile, and the volume is put back afterwards. Do Not Disturb does not matter.
- **A call** makes it soft, with long pauses, and it never turns the earpiece up.
- **Nobody answers:** it stops after 10 minutes (a reminder after 1), comes back 10 minutes later, three times at most, and then
  leaves a notification.
- **The phone was off:** up to 10 minutes late it still rings, later there is a notification.
- **Summer time:** 07:00 stays 07:00. A time that is skipped rings as much later, one that comes twice rings once.
- **A timer** counts the seconds themselves, whatever happens to the clock.
- **No session or no PipeWire:** it plays straight to the sound chip, and hands the speaker over when the session comes up.

The sound is made by `assets/make-sound` when the package is built. `test/all` runs every check.
