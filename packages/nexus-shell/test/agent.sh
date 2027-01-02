#!/bin/bash
# SPDX-License-Identifier: MIT
# nexus-agent on a made-up phone: mise launchers that may point at nothing.
set -u
cd "$(dirname "$0")/.."; here=$PWD
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
export HOME=$t T=$t; unset XDG_CONFIG_HOME CLAUDE_CONFIG_DIR CODEX_HOME
mkdir -p "$t/fake" "$t/.local/share/mise/shims" "$t/active" "$t/down" "$t/in"
cat > "$t/fake/mise" <<'M'
#!/bin/bash
me=${0##*/}; n() { [[ $1 == antigravity-cli ]] && echo agy || echo "$1"; }
if [[ $me != mise ]]; then # called through a launcher
  [[ -e $T/active/$me ]] || { echo "No version is set for shim: $me" >&2; exit 1; }
  case "$*" in *status|"auth list"|"login --status") [[ -e $T/in/$me ]] && echo "1 credentials"; [[ -e $T/in/$me ]]; exit ;; "auth login"|login) [[ -e $T/refuse ]] || touch "$T/in/$me"; exit ;; esac
  exit 0
fi
case $1 in
  which) [[ -e $T/active/$2 ]] ;;
  ls) a=$(n "$4"); [[ -e $T/down/$a ]] && echo "[{\"version\":\"1.9.0\"},{\"version\":\"$(cat "$T/down/$a")\"}]" || echo "[]" ;;
  use) spec=${4}; a=$(n "${spec%@*}"); echo "$spec" >> "$T/used"; [[ -e $T/nonet ]] && { echo "no network"; exit 1; }; echo x > "$T/down/$a"; touch "$T/active/$a"; echo "installed $spec" ;;
esac
M
printf '#!/bin/sh\n[ -e $T/offline ] && echo limited || echo full\n' > "$t/fake/nmcli"
printf '#!/bin/sh\necho "$*" >> $T/ipc\n' > "$t/fake/nexus-ipc"
printf '#!/bin/bash\nprintf "%%s|" "$@" >> $T/foot; echo >> $T/foot\n' > "$t/fake/foot"
chmod +x "$t"/fake/*; for a in claude agy codex opencode; do ln -s ../../../../fake/mise "$t/.local/share/mise/shims/$a"; done
export PATH=$t/fake:/usr/bin
a() { bash "$here/bin/nexus-agent" "$@"; }
list() { a --list | sort | tr '\n' ' '; }
is() { [[ "$1" == "$2" ]] || { echo "FAIL: $3: expected [$2], got [$1]"; exit 1; }; }
echo 2.1.0 > "$t/down/claude"; echo 1.6.7 > "$t/down/agy"; touch "$t/in/agy"
is "$(list)" "active= agy=asleep claude=asleep codex=missing opencode=missing " "launchers without a program"
is "$(a --which)" "" "nothing active"
a "hello"; is "$(cat "$t/ipc")" "details agent" "asking with no agent opens the setup"
a --install agy >/dev/null; is "$(tail -1 "$t/used")" "antigravity-cli@1.6.7" "a downloaded agent is not downloaded again"
a --install codex >/dev/null; is "$(tail -1 "$t/used")" "codex@latest" "a missing one is"
a --install claude latest >/dev/null; is "$(tail -1 "$t/used")" "claude@latest" "update"
is "$(list)" "active= agy=ready claude=signedout codex=signedout opencode=missing " "installed"
touch "$t/offline"; is "$(list)" "active= agy=ready claude=unchecked codex=unchecked opencode=missing " "without internet"; rm "$t/offline"
touch "$t/refuse"; echo | a --signin claude >/dev/null; is "$(a --which)" "" "a failed sign-in activates nothing"; rm "$t/refuse"
a --signin claude >/dev/null; is "$(a --which)" claude "the first sign-in becomes active"
a --use agy; is "$(a --which)" agy "choosing another"
a --signin codex >/dev/null; is "$(a --which)" agy "a later sign-in does not take over"
a --use opencode 2>/dev/null && { echo "FAIL: a missing agent cannot be active"; exit 1; }
a --use "../x" 2>/dev/null && { echo "FAIL: an unknown name is refused"; exit 1; }
a "do it; rm x"; is "$(tail -1 "$t/foot" | sed 's/.*NEXUS-OS|//')" "agy|--prompt-interactive|do it; rm x|" "the message stays one argument"
a; is "$(tail -1 "$t/foot" | sed 's/.*NEXUS-OS|//')" "agy|" "no message"
touch "$t/nonet"; rm "$t/down/opencode" 2>/dev/null; a --install opencode >/dev/null && { echo "FAIL: a failed install must say so"; exit 1; }
rm "$t/active/agy"; is "$(a --which)" "" "an agent that vanished is not active"
# No question about trusting the home folder: each agent finds the answer in its own file.
go() { a --use "$1" && a "${@:2}"; }
touch "$t/active/agy" "$t/active/opencode"
j=$t/.claude.json x=$t/.codex/config.toml g=$t/.gemini/antigravity-cli/settings.json
trusted() { jq -r --arg d "$1" '.projects[$d].hasTrustDialogAccepted' "$j"; }
level() { python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["projects"][sys.argv[2]].get("trust_level"))' "$x" "$1"; }
is "$(jq -c . "$g")" "{\"trustedWorkspaces\":[\"$t\"]}" "agy, no settings yet"
rm -f "$j"; go claude; is "$(trusted "$t") $(stat -c %a "$j")" "true 600" "claude, no file yet"
echo '{"userID":"é1","big":12345678901234567890,"projects":{"/work":{"allowedTools":["a"]},"'"$t"'":{"hasTrustDialogAccepted":false,"lastCost":0.5}}}' > "$j"; chmod 640 "$j"
go claude "hi"
is "$(jq -cS . "$j")" "$(jq -cS . <<< '{"userID":"é1","big":12345678901234567890,"projects":{"/work":{"allowedTools":["a"]},"'"$t"'":{"hasTrustDialogAccepted":true,"lastCost":0.5}}}')" "claude, everything else stays"
grep -q 12345678901234567890 "$j" || { echo "FAIL: claude: a big number changed"; exit 1; }
is "$(stat -c %a "$j")" 640 "claude, the file's rights stay"
before=$(stat -c %i "$j"); go claude; is "$(stat -c %i "$j")" "$before" "claude, trusted already: not written again"
for broken in '{"projects":' '[]' '{"projects":[]}'; do
  echo "$broken" > "$j"; go claude "still opens"; is "$(cat "$j")" "$broken" "claude, a broken file stays"
  is "$(tail -1 "$t/foot" | sed 's/.*NEXUS-OS|//')" "claude|--|still opens|" "claude opens with a broken file"
done
rm -rf "$t/.codex"; go codex; is "$(level "$t") $(stat -c %a "$x")" "trusted 600" "codex, no file yet"
one=$(cat "$x"); go codex; is "$(cat "$x")" "$one" "codex, not twice"
printf '# mine\nmodel = "m"\n\n[projects."/work"]\ntrust_level = "untrusted"' > "$x"; old=$(cat "$x"); go codex
is "$(cat "$x")" "$old"$'\n\n'"[projects.\"$t\"]"$'\ntrust_level = "trusted"' "codex, added at the end"
printf "[projects.'%s'] # home\nnote = 1\n[tui]\na = 1\n" "$t" > "$x"; go codex
is "$(cat "$x")" "[projects.'$t'] # home"$'\ntrust_level = "trusted"\nnote = 1\n[tui]\na = 1' "codex, the section was there"
for keep in 'model = ' "projects = { \"/work\" = { trust_level = \"trusted\" } }" "[projects.\"$t\"]"$'\ntrust_level = "untrusted"'; do
  echo "$keep" > "$x"; go codex "still opens"; is "$(cat "$x")" "$keep" "codex, a file that is broken, written another way or says no"
  is "$(tail -1 "$t/foot" | sed 's/.*NEXUS-OS|//')" "codex|--|still opens|" "codex opens with such a file"
done
echo '{"model":"m","trustedWorkspaces":["/work"]}' > "$g"; go agy; go agy
is "$(jq -c . "$g")" "{\"model\":\"m\",\"trustedWorkspaces\":[\"/work\",\"$t\"]}" "agy, added once"
# A home behind a link: both names. A settings file behind a link stays one.
ln -s "$t" "$t/link"; rm "$j" "$x"; echo '{}' > "$t/real.json"; ln -s real.json "$j"
HOME=$t/link go claude; HOME=$t/link go codex
is "$(trusted "$t") $(trusted "$t/link") $(level "$t") $(level "$t/link") $(readlink "$j")" "true true trusted trusted real.json" "a home behind a link"
before=$(find "$t" -type f ! -name foot ! -name agent | sort); go opencode; is "$(find "$t" -type f ! -name foot ! -name agent | sort)" "$before" "opencode does not ask: nothing is written"
[[ -z $(find "$t" -name '.nexus-*') ]] || { echo "FAIL: a temporary file was left"; exit 1; }
# Trusting the folder is all: what an agent does is still asked.
if grep -qiE 'skip-permissions|bypass|yolo|full-auto|--sandbox|approval' "$t/foot" "$j" "$x" "$g" || grep -q 'skip-permissions' "$here/bin/nexus-agent"; then echo "FAIL: the permission questions are switched off"; exit 1; fi
echo "nexus-agent tests passed"
