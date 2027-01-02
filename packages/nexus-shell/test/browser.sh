#!/bin/bash
# SPDX-License-Identifier: MIT
# Websites open in the sandbox if there is one, with every argument as it was given.
# PATH holds only stand-ins, so a real browser can never start.
set -eu
cd "$(dirname "$0")/.."
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT; export T=$t
unset NEXUS_NO_SANDBOX RC
mkdir "$t/all"
for p in nexus-sandbox brave chromium nexus-ipc; do
  printf '#!/bin/bash\n{ printf "<%%s>" %s "$@"; echo; } >> "$T/calls"\n' "$p" > "$t/all/$p"
  [ $p != nexus-sandbox ] || echo 'exit ${RC:-0}' >> "$t/all/$p"
  chmod +x "$t/all/$p"
done
# run EXIT CALL "PROGRAMS" COMMAND...: with only these programs installed, exactly this is started
run() {
  local want=$1 call=$2 have=$3 got=0 p started; shift 3
  rm -rf "$t/bin" "$t/calls"; mkdir "$t/bin"; : > "$t/calls"
  for p in $have; do cp "$t/all/$p" "$t/bin/"; done
  PATH=$t/bin /bin/bash "bin/$1" "${@:2}" 2>/dev/null || got=$?
  started=$(tr -d '\n' < "$t/calls")
  [ "$got $started" = "$want $call" ] || { echo "FAIL: $* (installed: $have): $got $started, not $want $call"; exit 1; }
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
# The sandbox refuses (75: open outside it) or fails: say so, pass it on, and never start the browser without it
for p in "nexus-webapp --app=" "nexus-browser "; do
  sandbox="<nexus-sandbox><--profile><brave><--><brave><${p#* }$url>"
  RC=75 run 75 "$sandbox<nexus-ipc><toast><CLOSE BROWSER FIRST>" "$every" ${p% *} $url
  for rc in 1 127 143; do RC=$rc run $rc "$sandbox" "$every" ${p% *} $url; done
done
# The Browser button and web links can use it
d=apps/nexus-browser.desktop
if command -v desktop-file-validate >/dev/null; then out=$(desktop-file-validate $d 2>&1) && [ -z "$out" ] || { echo "FAIL: $d: $out"; exit 1; }; fi
grep -qx 'Exec=nexus-browser %U' $d && grep -qx 'MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;' $d || { echo "FAIL: $d: does not open links in nexus-browser"; exit 1; }
grep -q 'name: "Browser",.* app: root.pick(\["nexus-browser", "brave-browser", ' shell/shell.qml || { echo "FAIL: the Browser button does not take nexus-browser first"; exit 1; }
echo "browser tests passed"
