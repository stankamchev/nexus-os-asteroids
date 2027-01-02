# Nexus-OS for the Nothing Phone (3a)

Arch Linux ARM and Hyprland on a phone, with its own touch interface, its own kernel build and a coding agent at the centre instead of an app store.

![An illustration of the Nothing Phone (3a) turning around and showing Nexus-OS](docs/images/nothing-phone-3a.gif)

> **Work in progress, for one phone model.** It is installed in the phone's own storage and starts without a computer, see [Installing](#installing). A ready image for other people is not published yet. Flashing a phone can make it unusable: read [Safety](#safety) first.

## The phone

The **Nothing Phone (3a)** is a 2025 Android phone by the London company Nothing, known for its see-through look and the light strips ("Glyph") around the cameras. Its codename is `asteroids`.

| | |
|---|---|
| Chip | Qualcomm Snapdragon 7s Gen 3 (SM7635, `milos` in Linux) |
| Graphics | Adreno 810 |
| Screen | 6.77" AMOLED, 1080 × 2392, 120 Hz |
| Modem | 5G, calls over VoLTE |
| Normally runs | Android (Nothing OS) |

## What it looks like

| Home | Lock screen | Agent | Keyboard |
|---|---|---|---|
| <img src="docs/images/home.jpg" width="200" alt="Home screen with system summary, live brief and agent prompt"> | <img src="docs/images/lock.jpg" width="200" alt="Lock screen with clock"> | <img src="docs/images/agent.jpg" width="200" alt="Agent screen waiting for a request"> | <img src="docs/images/keyboard.jpg" width="200" alt="On-screen keyboard over the wallpaper"> |

| PERF_GUARD | Its process map | FAULT_GUARD | Files |
|---|---|---|---|
| <img src="docs/images/perfguard.jpg" width="200" alt="PERF_GUARD showing load, heat and battery drain"> | <img src="docs/images/perfguard-processes.jpg" width="200" alt="Map of running programs by size"> | <img src="docs/images/faultguard.jpg" width="200" alt="FAULT_GUARD listing crashes by system layer"> | <img src="docs/images/files-boxes.jpg" width="200" alt="Files app in boxes view"> |

The PERF_GUARD, FAULT_GUARD and Files pictures show made-up test data.

## What is different

- **The agent does the work and asks first.** You write or speak a request on the home screen. A coding agent (Claude Code or Antigravity, with your own account) carries it out and asks before it changes anything.
- **The phone looks after itself.** PERF_GUARD finds what slows or drains it. FAULT_GUARD notices crashes, failed services and broken packages. Both write a report with private data removed, and can hand it to your agent for repair.
- **Made for fingers.** Gestures, quick settings, notifications, lock screen and keyboard are written for a phone, on top of an ordinary Hyprland session.
- **An ordinary Arch system underneath.** `pacman`, systemd and a terminal, with nothing hidden.

## What works

| Works | Partly | Not yet |
|---|---|---|
| Screen at 120 Hz, touch, graphics | Calls and SMS: work, still being tested | Fingerprint reader |
| Installed on the phone, starts by itself in about 11 seconds | Cameras: work, slow in places | A ready image to download |
| Wi-Fi, Bluetooth, mobile data | Charging: works, slower than it should be | Own phone, messages and contacts apps |
| Sound, microphones, vibration | Video chip: VP9 and H.264, new kernel only | Settings app, double-tap to wake |
| Sleep and wake, Android apps through Waydroid | | |

## What is in here

| Folder | What it is |
|---|---|
| [`packages/linux-nexus-asteroids`](packages/linux-nexus-asteroids) | The kernel: patches, settings and build script for Linux 7.3-rc6 |
| [`packages/nexus-device-asteroids`](packages/nexus-device-asteroids) | Hardware support: modem, sensors, cameras, sound, graphics, USB |
| [`packages/nexus-shell`](packages/nexus-shell) | The phone interface: home, lock, quick settings, keyboard, calls |
| [`packages/nexus-do`](packages/nexus-do) | Carries out simple orders in English and Bulgarian, without AI |
| [`packages/nexus-alarm`](packages/nexus-alarm) | Alarms, timers and reminders that wake the phone |
| [`packages/nexus-charge`](packages/nexus-charge) | Smart charging: stops at 80%, full in time for the alarm |
| [`packages/nexus-boost`](packages/nexus-boost) | Lowest speed for what draws the screen; needs kernel nexus2 |
| [`packages/nexus-system`](packages/nexus-system) | System settings and `nexus-update` |
| [`packages/nexus-perfguard`](packages/nexus-perfguard) | PERF_GUARD: what slows or drains the phone |
| [`packages/nexus-faultguard`](packages/nexus-faultguard) | FAULT_GUARD: crashes, failed services, broken packages |
| [`packages/nexus-check`](packages/nexus-check) | Tests every repair and package with fixed rules, and puts bad changes back |
| [`packages/nexus-files`](packages/nexus-files) | The Files app |
| [`packages/nexus-video`](packages/nexus-video) | Lets Brave use the phone's video chip |
| [`packages/nexus-waydroid`](packages/nexus-waydroid) | Keeps Android apps away from storage and cameras |
| [`packages/obsidian-bin`](packages/obsidian-bin) | Obsidian, packed from its official build |
| [`tools`](tools) | `repack`, `rehearse`, `send-notes`, `measure-phone` and a memory speed test |
| [`docs/INSTALL.md`](docs/INSTALL.md) | How the phone was installed, step by step |
| [`docs/images`](docs/images) | The pictures on this page |

## Installing

Nexus-OS lives on slot B, next to the original Android system on slot A. The install goes in eleven checked steps: unlock, first start from the computer, full backup, firmware from your own phone, system image, slot check, trial start, writing `boot_b`, marking the slot, and a restart without the cable. All of them passed on the test phone on 27 and 28 December 2026.

[The whole procedure](docs/INSTALL.md)

## Building

Each folder in `packages` is an Arch package. Build it with `makepkg`, on the phone or on another ARM machine:

```bash
cd packages/nexus-shell && makepkg -f
```

Most packages have their own checks, which also run without a phone (some need `python-pytest`):

```bash
packages/nexus-shell/test/all
```

The kernel is built on a PC; see [its README](packages/linux-nexus-asteroids/README.md). It still takes its start-up part (initramfs, busybox, kexec) from an earlier build, so this repository alone does not give you a bootable image.

**Not included:** firmware. It belongs to Qualcomm and Nothing and has to come from your own phone.

## Safety

- Only slot B is used. Slot A keeps the original system and is never written.
- Only `userdata` and, with the owner's yes, `boot_b` may be written. Every other partition stays read-only, above all the modem's calibration data, which cannot be replaced.
- The graphics chip stays at 1050 MHz or less. Above that it becomes unstable.
- Unlocking the boot loader erases the phone. You do all of this at your own risk.

## Licence

MIT, see [LICENSE](LICENSE). The kernel patches are GPL-2.0 and the Share Tech Mono font is OFL 1.1. Where a folder has its own licence file, that one applies.

Nexus-OS is not connected with Nothing Technology. The phone in the animation is our own drawing.
