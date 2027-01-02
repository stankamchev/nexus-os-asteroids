# nexus-charge

Smart charging. The battery ages more slowly when it is not kept full, so the phone stops at 80% and fills up only when that is useful.

- **Limit:** 80 to 100%, in steps of 5. When the battery has dropped 5% below it, charging starts again.
- **Auto:** with an alarm set (`nexus-alarm`), the phone holds at the limit overnight and is full half an hour before the alarm.
  Without an alarm it uses the usual time of unplugging, once 7 mornings in 30 days agree within 45 minutes. By day it only holds.
  How long the rest takes is learned on this phone; the first guess is 2 hours and 20 minutes from 80%.
- **Now:** to 100% once, until the cable is out.
- **Full charge now and then:** after 10 cycles or 30 days, overnight, so the percentage stays right.
- **Hot:** from 42 °C the charging pauses until 38 °C. The charger takes no goal under 55%, so below that it goes on.

```
nexus-charge status [--json]
nexus-charge limit 80|85|90|95|100
nexus-charge auto on|off
nexus-charge now            # and: now off
```

The owner needs no password. `/run/nexus-charge/state.json` has the same as `status --json`. Off the cable nothing runs, so
`percent` there is the one from the unplugging.

## How it runs

The udev rule starts `nexus-charge.service` when a cable or pad gives power, and the service ends 5 seconds after that is over.
It also runs once at start-up to set the limit, and when an order comes in through `/run/nexus-charge/sock` (only the owner and root).
While the phone is awake it looks once a minute. That clock stands still during sleep; only the start of the last charge wakes the
phone, with one alarm timer. Otherwise it uses the moments when the battery driver wakes the phone anyway.

`nexuscharge/decide.py` makes every decision and touches nothing. `nexuscharge/daemon.py` reads `/sys` and writes only
`charge_control_end_threshold` and `charge_control_start_threshold`. Settings and what was learned: `/var/lib/nexus-charge/saved.json`.

Removing the package, or a crash, sets the charger back to 100%. A restart or an update keeps the limit. Stopping the service
by hand keeps it too: run `nexus-charge limit 100` first.

## Does the charger obey?

The driver reports success even when the charging firmware refuses, so the service watches what really happens:

- `obeys` is `false` when it still charges 5 minutes after reaching 3% above the goal, `true` when it has held for 5 minutes, else `null`.
- This phone once stopped at the goal as told, but did not start again when only the end was raised. The service therefore
  raises the start above the present percentage too. If that is not enough, the text asks for a replug, and from
  then on nothing is promised for the morning: it holds at the limit, charges to 100% in one go when it has to, and does not pause
  for heat, because the battery could stay empty. A new kernel gets a new chance.

`test/all` runs every check, with whole nights on a made-up phone.
