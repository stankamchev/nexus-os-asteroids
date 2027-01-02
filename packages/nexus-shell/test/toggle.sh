#!/bin/bash
# SPDX-License-Identifier: MIT
# Airplane mode brings back exactly what was on before, and does not call that a failure.
set -u
cd "$(dirname "$0")/.."
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT; export T=$t XDG_STATE_HOME=$t/state
mkdir "$t/fake"
printf '#!/bin/sh\necho "$*" >> $T/calls\n[ "$*" = "radio wifi" ] && cat $T/wifi; :\n' > "$t/fake/nmcli"
printf '#!/bin/sh\necho "bt $*" >> $T/calls\n[ "$*" = show ] && cat $T/bt; :\n' > "$t/fake/bluetoothctl"
printf '#!/bin/sh\n:\n' > "$t/fake/rfkill"; chmod +x "$t"/fake/*; export PATH=$t/fake:/usr/bin
for case in "enabled yes" "enabled no" "disabled yes" "disabled no"; do
  set -- $case; echo "$1" > "$t/wifi"; echo "Powered: $2" > "$t/bt"
  bash bin/nexus-toggle airplane on || { echo "FAIL: on ($case)"; exit 1; }
  : > "$t/calls"; bash bin/nexus-toggle airplane off || { echo "FAIL: off ends with an error ($case)"; exit 1; }
  got="$(grep -c "radio wifi on" "$t/calls") $(grep -c "power on" "$t/calls")"
  want="$([ "$1" = enabled ] && echo 1 || echo 0) $([ "$2" = yes ] && echo 1 || echo 0)"
  [ "$got" = "$want" ] || { echo "FAIL: $case: $got, not $want"; exit 1; }
done
echo "switch tests passed"
