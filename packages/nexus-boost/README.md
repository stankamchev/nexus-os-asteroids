# nexus-boost

Tells the kernel which programs must not start slowly and which ones may take their time. Needs `linux-nexus-asteroids` nexus2 or later (`CONFIG_UCLAMP_TASK_GROUP`). On an older kernel it does nothing and reports nothing.

| Who | Limit | What it means on this phone |
|---|---|---|
| `session.slice`: Hyprland, the shell, sound, and the apps started from the shell | at least 20% | a small core runs at 1.0 GHz or more, a big one at 0.63 GHz or more, but only while it has work |
| `background.slice` | at most 50% | a big core asks for 1.5 GHz at most. Nothing of ours is in there yet: put `Slice=background.slice` into a user unit to use it |
| real-time threads | no fixed speed | the kernel's default would run them at full speed on the fastest core once any limit is set |

**Why so low.** The kernel needs a few hundredths of a second to see that a program got busy. The floor covers that time. 20% is about half the speed of a small core and the second lowest step of a big one. Higher costs battery, because apps in the background share the floor: they are in the same group as Hyprland.

**No cost at rest.** It runs once at login and once when the screen starts, then ends. A core without work sleeps as before, whatever the floor says. The limits of the power saver are stronger than the floor.

**Not measured yet.** Compare with `tools/measure-phone`, and battery use with PERF_GUARD.

Look at it: `cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/session.slice/cpu.uclamp.min` (20.00).
Switch it off until the next start of the screen: `echo 0 >` the same file.

`test/all` needs no phone.
