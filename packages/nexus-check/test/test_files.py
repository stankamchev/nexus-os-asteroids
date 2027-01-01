import os
import shutil
import subprocess

import pytest
from nexuscheck import files

UNIT = "[Unit]\nDescription=x\n[Service]\nExecStart=/usr/bin/true\n"
GOOD = [
    ("/usr/share/x/a.lua", "local a = { 1 }\n"), ("/usr/share/x/a.py", "#!/usr/bin/python3\nx = 1\n"), ("/usr/bin/x", "#!/bin/bash\nif true; then echo 1; fi\n"),
    ("/etc/systemd/system/x.service", UNIT), ("/etc/systemd/user/x.service", UNIT), ("/usr/lib/systemd/system/x@.service", UNIT),
    ("/etc/systemd/system/x.service.d/a.conf", "# why\n[Service]\nEnvironment=\"A=1\" \\\n  \"B=2\"\n"),
    ("/etc/udev/rules.d/90-x.rules", 'SUBSYSTEM=="leds", MODE="0660"\n'), ("/etc/pipewire/pipewire.conf.d/a.conf", "context.properties = { log.level = 2 }\n"),
    ("/etc/x/a.json", "{}"), ("/etc/x/a.toml", "a = 1\n"), ("/etc/x/a.xml", "<a/>"), ("/etc/sysctl.d/9.conf", "; x\nvm.swappiness = 10\n-net.x.y = 1\n"),
    ("/etc/pam.d/x", "#%PAM-1.0\nauth include system-login\n-session optional pam_none.so\naccount [success=1 default=ignore] pam_unix.so\n"),
    ("/etc/fstab", "/dev/sda13 / ext4 rw 0 1\n"), ("/usr/share/applications/a.desktop", "[Desktop Entry]\nType=Application\nName=A\nExec=true\n"),
    ("/x/.config/autostart/a.desktop", "[Desktop Entry]\nHidden=true\n"),
    ("/usr/share/x/a.qml", "import QtQuick\nimport Nowhere\nItem { width: 3; Nope {} }\n"), ("/etc/strange.thing", "@@@"),
]
BAD = [
    ("/usr/share/x/a.lua", "local a = {\n"), ("/usr/share/x/a.py", "def (\n"), ("/usr/bin/x", "#!/bin/bash\nif true; then echo 1\n"), ("/usr/bin/y", "#!/usr/bin/env python3\nx = (\n"),
    ("/etc/systemd/system/x.service", UNIT + "Restrat=yes\n"), ("/etc/systemd/system/x.service", UNIT + "Restart=banana\n"), ("/etc/systemd/user/x.service", UNIT + "Restrat=yes\n"),
    ("/etc/systemd/system/x.service.d/a.conf", "Environment=A=1\n"), ("/etc/systemd/system/x.service.d/a.conf", "[Service]\nnonsense\n"),
    ("/etc/udev/rules.d/90-x.rules", 'SUBSYSTEM="leds", FOO==\n'), ("/etc/pipewire/pipewire.conf.d/a.conf", "a = [ 1\n"),
    ("/etc/x/a.json", "{"), ("/etc/x/a.toml", "a = \n"), ("/etc/x/a.xml", "<a>"), ("/etc/sysctl.d/9.conf", "vm.swappiness 10\n"),
    ("/etc/pam.d/x", "auth sometimes pam_unix.so\n"), ("/etc/fstab", "x y\n"), ("/etc/pacman.conf", "[options]\nFoo = 1\n"), ("/etc/sudoers.d/x", "%wheel ALL=(ALL\n"),
    ("/usr/share/x/a.qml", "import QtQuick\nItem { width: 3 height }\n"), ("/usr/share/applications/a.desktop", "[Desktop Entry]\nName=A\n"),
]
FORBIDDEN = [
    ("/etc/systemd/system/a.service", UNIT.replace("/usr/bin/true", "/usr/bin/rmtfs -r -P -s")), ("/etc/environment", "FD_MESA_DEBUG=gmem\n"),
    ("/x/.config/environment.d/a.conf", "FD_MESA_DEBUG=noubwc,gmem\n"), ("/x/.config/hypr/a.lua", 'hl.env("FD_MESA_DEBUG", "gmem")\n'),
    ("/etc/systemd/sleep.conf", "[Sleep]\nSuspendState=mem\n"), ("/etc/systemd/sleep.conf.d/99.conf", "[Sleep]\nMemorySleepMode=deep\n"),
    ("/etc/udev/rules.d/99-a.rules", 'KERNEL=="3d00000.gpu", ATTR{max_freq}="1150000000"\n'), ("/etc/tmpfiles.d/a.conf", "w /sys/class/devfreq/3d00000.gpu/max_freq - - - - 1200000000\n"),
    ("/etc/udev/rules.d/99-b.rules", 'KERNEL=="x", ATTR{spm_lvl}="3"\n'), ("/var/lib/waydroid/waydroid.cfg", "persist.waydroid.multi_windows = true\n"),
    ("/usr/local/bin/a", "#!/bin/sh\nblockdev --setrw /dev/sda5\n"), ("/usr/local/bin/b", "#!/bin/sh\ndd if=x of=/dev/sde40\n"), ("/usr/local/bin/c", "#!/bin/sh\nfastboot flash boot_a x\n"),
    ("/etc/ssh/sshd_config.d/a.conf", "PasswordAuthentication yes\n"), ("/etc/sudoers.d/a", "%wheel ALL=(ALL) NOPASSWD: ALL\n"), ("/etc/pam.d/a", "auth sufficient pam_permit.so\n"),
    ("/etc/pacman.conf", "[options]\nSigLevel = Never\n"),
]


def put(root, path, text):
    p = str(root) + path
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    os.chmod(p, 0o440 if "sudoers" in p else 0o644)
    return p


def fails(x):
    return [t for level, _, t in x if level == "FAIL"]


@pytest.mark.parametrize("path,text", GOOD)
def test_good(tmp_path, path, text):
    put(tmp_path, path, text)
    found = files.one(path, root=str(tmp_path))
    assert not fails(found) and not any("not installed" in x[2] for x in found), found


@pytest.mark.parametrize("path,text", BAD + FORBIDDEN)
def test_bad(tmp_path, path, text):
    put(tmp_path, path, text)
    assert fails(files.one(path, root=str(tmp_path)))


def test_comments_do_not_count(tmp_path):
    put(tmp_path, "/etc/environment", "# never FD_MESA_DEBUG=gmem\n")
    put(tmp_path, "/usr/bin/x", "#!/bin/bash\n# rmtfs -P writes to the modem\n[[ $(readlink rmtfs.service) == x && $f != *' -P'* ]]\n")
    assert files.one("/etc/environment", root=str(tmp_path)) == files.one("/usr/bin/x", root=str(tmp_path)) == []


def test_what_was_there_before_is_not_blamed(tmp_path):
    put(tmp_path, "/etc/sudoers.d/a", "%wheel ALL=(ALL) NOPASSWD: ALL\nalice ALL=(ALL) ALL\n")
    old = put(tmp_path, "/old", "%wheel ALL=(ALL) NOPASSWD: ALL\n")
    assert not fails(files.one("/etc/sudoers.d/a", old, root=str(tmp_path)))


@pytest.mark.parametrize("path", ["/etc/systemd/sleep.conf.d/10-nexus.conf", "/etc/udev/rules.d/80-asteroids-gpu.rules", "/etc/udev/rules.d/10-nexus-storage.rules", "/etc/systemd/system/rmtfs.service",
                                  "/etc/systemd/system/faultguardd.service.d/x.conf", "/usr/lib/nexus-check/nexuscheck/rules.py", "/etc/pacman.conf", "/etc/sudoers"])
def test_protected_files_may_not_even_go(tmp_path, path):
    assert fails(files.one(path, root=str(tmp_path)))


def test_emptied_and_open_files(tmp_path):
    put(tmp_path, "/etc/a", "\n")
    assert fails(files.one("/etc/a", put(tmp_path, "/old", "x = 1\n"), root=str(tmp_path)))
    os.chmod(put(tmp_path, "/etc/b", "x\n"), 0o666)
    assert fails(files.one("/etc/b", root=str(tmp_path)))


def test_missing_program_and_missing_tool(tmp_path, monkeypatch):
    p = put(tmp_path, "/systemd/user/x.service", UNIT.replace("/usr/bin/true", "/nope/x"))
    assert "not there" in fails(files.one(p))[0]
    monkeypatch.setattr(files.shutil, "which", lambda *a, **k: None)
    found = files.one(put(tmp_path, "/a.lua", "x = {"))
    assert found[0][0] == "note" and "not installed" in found[0][2]  # never counted as a pass in silence


def test_only_comments(tmp_path):
    p, old = put(tmp_path, "/a.toml", "# new\na  = 1\n"), put(tmp_path, "/old", "a = 1\n")
    assert "nothing works differently" in files.judge([(p, old)])[0][2]
    put(tmp_path, "/a.toml", "a = 2\n")
    assert files.judge([(p, old)]) == []


@pytest.mark.skipif(not shutil.which("bsdtar"), reason="no bsdtar")
def test_package(tmp_path):
    put(tmp_path / "p", "/usr/share/x/a.lua", "x = 1\n"), put(tmp_path / "p", "/.PKGINFO", "pkgname = x\n")
    put(tmp_path / "p", "/etc/systemd/sleep.conf.d/10-nexus.conf", "[Sleep]\nSuspendState=freeze\n")  # our own package may bring it
    pack = lambda: subprocess.run(["bsdtar", "-cf", str(tmp_path / "x.pkg.tar"), "-C", str(tmp_path / "p"), ".PKGINFO", "usr", "etc"], check=True)
    pack()
    assert files.package(str(tmp_path / "x.pkg.tar")) == []
    put(tmp_path / "p", "/usr/share/x/a.lua", "x = {\n"), put(tmp_path / "p", "/etc/x/run", "#!/bin/sh\nrmtfs -P\n")
    pack()
    found = files.package(str(tmp_path / "x.pkg.tar"))
    assert {x[1] for x in found} == {"/usr/share/x/a.lua", "/etc/x/run"}
    (tmp_path / "no").write_text("x")
    assert fails(files.package(str(tmp_path / "no")))
