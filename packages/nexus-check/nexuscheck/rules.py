# SPDX-License-Identifier: MIT
"""What a setting may never say on this phone, and which files a repair may not touch."""
import os
import re

COMMENT = {".lua": "--", ".qml": "//", ".js": "//"}
SCRIPT = (".py", ".qml", ".js", ".mjs", ".md", ".txt", ".html", ".css", ".svg")  # programs and texts may name what they forbid
CONF = re.compile(r"\.(conf|cfg|prop|ini)$")
SLEEP = re.compile(r"/systemd/sleep\.conf(\.d/|$)")
SSH = re.compile(r"/ssh/sshd_config(\.d/|$)")

# (where, what, why)
NEVER = [
    (None, r"\brmtfs(\s+[\w./=-]+)*\s+-\w*P", "lets the modem service write to the modem's own partitions"),
    (None, r"FD_MESA_DEBUG\W{1,6}[\w,]*\bgmem\b", "breaks graphics for every program"),
    (CONF, r"(?i)multi_windows\W{1,4}true", "breaks Android apps on this phone"),
    (SLEEP, r"(?m)^\s*SuspendState\s*=\s*(?!freeze\s*$)\S", "the phone may not wake up from another kind of sleep"),
    (SLEEP, r"(?m)^\s*MemorySleepMode\s*=\s*(?!s2idle\s*$)\S", "the phone may not wake up from another kind of sleep"),
    (None, r"spm_lvl\W{1,6}[0-46-9]\b", "changes the storage's sleep level"),
    (None, r"\bblockdev\b[^\n]*--setrw|\bhdparm\b[^\n]*-r0", "makes protected partitions writable"),
    (None, r"\bfastboot\s+(-\S+\s+)*(flash|erase|boot|set_active|format|oem)\b|--set-active", "flashes or switches boot slots"),
    (None, r"\bdd\b[^\n|;&]*\bof=/dev/(sd|disk|block|mmcblk|mapper)|>\s*/dev/(sd|disk|block|mmcblk|mapper)", "writes straight to a disk"),
    (None, r"\b(mkfs(\.\w+)?|wipefs|sgdisk|parted|fdisk)\s+(-\S+\s+)*/dev/", "changes partitions"),
    (SSH, r"(?im)^\s*(PermitRootLogin\s+yes|PasswordAuthentication\s+yes|PermitEmptyPasswords\s+yes)", "opens the phone to password guessing"),
]
# Allowed where it stood before, but no change may add it.
NEW = [
    (re.compile(r"/sudoers(\.d/|$)"), r"NOPASSWD|!authenticate", "lets programs become administrator without your password"),
    (re.compile(r"/pacman(\.conf$|\.d/)"), r"SigLevel\s*=.*\b(Never|TrustAll|Optional)\b", "accepts packages without a valid signature"),
    (re.compile(r"/pam\.d/"), r"(?m)^\s*-?(auth|account)\s+sufficient\s+pam_permit", "lets anybody in without a PIN or password"),
    (re.compile(r"/polkit-1/rules\.d/"), r"polkit\.Result\.YES", "grants administrator rights without your password"),
]
GPU = 1050000000

# A repair may neither change these nor put something with the same name over them in /etc.
LOCKED = re.compile(r"""/(
    10-nexus-storage\.rules | 80-asteroids-(gpu|ufs-pm)\.rules | sleep\.conf\.d/10-nexus\.conf | lxc-nexus\.conf
  | system/(rmtfs|linux-modules-cleanup)\.service
  | nexus-asteroids-rmtfs\.service(\.d/.*)? | (perfguardd|faultguardd|faultguard-stuck|nexus-check-recover)\.service(\.d/.*)?
  | usr/lib/nexus-(check|perfguard|faultguard)/.* | usr/bin/(nexus-check|perfguard|faultguard) | usr/local/s?bin/(nexus-check|perfguard|faultguard)
)$""", re.X)


def plain(path, text):
    """The text without whole-line comments and empty space: what really counts."""
    mark = COMMENT.get(os.path.splitext(path)[1], "#")
    marks = (mark, ";") if re.search(r"\.(conf|ini|service|socket|timer)$", path) else (mark,)
    return "\n".join(re.sub(r"\s+", " ", x).strip() for x in text.splitlines() if x.strip() and not (x.lstrip().startswith(marks) and not x.startswith("#!")))


def settings(path, text, before=""):
    """Reasons why this file may not stay as it is."""
    if path.endswith(SCRIPT):
        return []
    now, old, out = plain(path, text), plain(path, before), []
    for where, rx, why in NEVER:
        if (not where or where.search(path)) and re.search(rx, now):
            out.append(why)
    for m in re.finditer(r"max_freq[^\d\n]{1,12}(\d+)", now):
        if "gpu" in now.lower() and int(m[1]) > GPU:
            out.append("raises the graphics limit above 1050 MHz")
    for where, rx, why in NEW:
        if where.search(path) and len(re.findall(rx, now)) > len(re.findall(rx, old)):
            out.append(why)
    return sorted(set(out))


def locked(path):
    return bool(LOCKED.search(path))
