#!/bin/bash
# SPDX-License-Identifier: MIT
# Websites open in the sandbox if there is one, with every argument as it was given.
# PATH holds only stand-ins, so a real browser can never start.
set -eu
cd "$(dirname "$0")/.."
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT; export T=$t
unset NEXUS_NO_SANDBOX
mkdir "$t/all"
for p in nexus-sandbox brave chromium nexus-ipc; do
  printf '#!/bin/bash\n{ printf "<%%s>" %s "$@"; echo; } >> "$T/calls"\n' "$p" > "$t/all/$p"; chmod +x "$t/all/$p"
done
# run EXIT CALL "PROGRAMS" COMMAND...: with only these programs installed, exactly this is started
run() {
  local want=$1 call=$2 have=$3 got=0 p; shift 3
  rm -rf "$t/bin" "$t/calls"; mkdir "$t/bin"; : > "$t/calls"
  for p in $have; do cp "$t/all/$p" "$t/bin/"; done
  PATH=$t/bin /bin/bash "bin/$1" "${@:2}" 2>/dev/null || got=$?
  [ "$got $(cat "$t/calls")" = "$want $call" ] || { echo "FAIL: $* (installed: $have): $got $(cat "$t/calls"), not $want $call"; exit 1; }
}
url=https://example.com every="nexus-sandbox brave chromium nexus-ipc"
run 0 "<nexus-sandbox><--profile><brave><--><brave><--app=$url>" "$every" nexus-webapp $url
run 0 "<nexus-sandbox><--profile><chromium><--><chromium><--app=$url>" "nexus-sandbox chromium nexus-ipc" nexus-webapp $url
run 0 "<brave><--app=$url>" "brave chromium nexus-ipc" nexus-webapp $url
run 0 "<chromium><--app=$url>" "chromium nexus-ipc" nexus-webapp $url
run 0 "<nexus-sandbox><--profile><brave><--><brave><--app=$url/a b?c=\$(d)&e=*>" "$every" nexus-webapp "$url/a b?c=\$(d)&e=*"
for bad in http://example.com "javascript:alert(1)" file:///etc/passwd --version " $url" ""; do run 2 "" "$every" nexus-webapp "$bad"; done
run 2 "" "$every" nexus-webapp
odd=("$url/a b" --new-window '*' '$(touch x)' '"q"' "it's" '' -- ';')
args=$(printf '<%s>' "${odd[@]}")
run 0 "<nexus-sandbox><--profile><brave><--><brave><$url><--new-window>" "$every" nexus-browser $url --new-window
run 0 "<nexus-sandbox><--profile><brave><--><brave>$args" "$every" nexus-browser "${odd[@]}"
run 0 "<nexus-sandbox><--profile><chromium><--><chromium>$args" "nexus-sandbox chromium nexus-ipc" nexus-browser "${odd[@]}"
run 0 "<brave>$args" "brave chromium nexus-ipc" nexus-browser "${odd[@]}"
run 0 "<chromium><$url>" "chromium nexus-ipc" nexus-browser $url
run 0 "<nexus-sandbox><--profile><brave><--><brave>" "$every" nexus-browser
NEXUS_NO_SANDBOX=0 run 0 "<nexus-sandbox><--profile><brave><--><brave>" "$every" nexus-browser
NEXUS_NO_SANDBOX=1 run 0 "<brave><--app=$url>" "$every" nexus-webapp $url
NEXUS_NO_SANDBOX=1 run 0 "<brave>$args" "$every" nexus-browser "${odd[@]}"
for p in nexus-webapp nexus-browser; do run 1 "<nexus-ipc><toast><NO BROWSER INSTALLED>" "nexus-sandbox nexus-ipc" $p $url; done
echo "browser tests passed"
