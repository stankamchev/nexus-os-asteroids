# Nexus-OS for the Nothing Phone (3a)

Arch Linux ARM and Hyprland on a phone, with its own touch interface, its own kernel build and a coding agent at the centre instead of an app store.

![An illustration of the Nothing Phone (3a) turning around and showing Nexus-OS](docs/images/nothing-phone-3a.gif)

> **Work in progress, for one phone model.** There is no installer yet. What is here is the source of the packages that run on the developer's own phone. Flashing a phone can make it unusable: read [Safety](#safety) first.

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
| Wi-Fi, Bluetooth, mobile data | Cameras: work, slow in places | An installer |
| Sound, microphones, vibration | Charging: works, slower than it should be | Own phone, messages and contacts apps |
| Sleep and wake | Video chip: VP9 and H.264, new kernel only | Settings app, double-tap to wake |
| Android apps through Waydroid | | |

## What is in here

| Folder | What it is |
|---|---|
| [`packages/linux-nexus-asteroids`](packages/linux-nexus-asteroids) | The kernel: patches, settings and build script for Linux 7.3-rc6 |
| [`packages/nexus-device-asteroids`](packages/nexus-device-asteroids) | Hardware support: modem, sensors, cameras, sound, graphics, USB |
| [`packages/nexus-shell`](packages/nexus-shell) | The phone interface: home, lock, quick settings, keyboard, calls |
| [`packages/nexus-system`](packages/nexus-system) | System settings and `nexus-update` |
| [`packages/nexus-perfguard`](packages/nexus-perfguard) | PERF_GUARD: what slows or drains the phone |
| [`packages/nexus-faultguard`](packages/nexus-faultguard) | FAULT_GUARD: crashes, failed services, broken packages |
| [`packages/nexus-files`](packages/nexus-files) | The Files app |
| [`packages/nexus-video`](packages/nexus-video) | Lets Brave use the phone's video chip |
| [`packages/nexus-waydroid`](packages/nexus-waydroid) | Keeps Android apps away from storage and cameras |
| [`packages/obsidian-bin`](packages/obsidian-bin) | Obsidian, packed from its official build |
| [`tools`](tools) | `repack`, `rehearse` and a memory speed test |
| [`docs/images`](docs/images) | The pictures on this page |

## Building

Each folder in `packages` is an Arch package. Build it with `makepkg`, on the phone or on another ARM machine:

```bash
cd packages/nexus-shell && makepkg -f
```

Most packages have their own checks, which also run without a phone (some need `python-pytest`):

```bash
packages/nexus-shell/test/all
```

The kernel is built on a PC; see [its README](packages/linux-nexus-asteroids/README.md). It still takes its start-up part (initramfs, busybox, kexec) from an omamobile build, so this repository alone does not give you a bootable image.

**Not included:** firmware. It belongs to Qualcomm and Nothing and has to come from your own phone.

## Safety

- Only slot B is used. Slot A keeps the original system and is never written.
- Only `userdata` and, with the owner's yes, `boot_b` may be written. Every other partition stays read-only, above all the modem's calibration data, which cannot be replaced.
- The graphics chip stays at 1050 MHz or less. Above that it becomes unstable.
- Unlocking the boot loader erases the phone. You do all of this at your own risk.

## Thanks and licences

This project started from other people's work, and parts of it are still here:

- [omamobile](https://github.com/omamobile/omamobile) by Derek Ross and contributors (MIT), and its [kernel](https://github.com/omamobile/linux-omamobile) (GPL-2.0)
- [Omarchy](https://github.com/omacom/omarchy) by David Heinemeier Hansson (MIT)
- The Linux, Arch Linux ARM, Hyprland, Quickshell, Mesa, libcamera and Waydroid projects

Nexus-OS is independent and not connected with any of them, nor with Nothing Technology. Product names belong to their owners. The phone in the animation is our own drawing, not a product photo.

The code is under the [MIT licence](LICENSE), apart from the kernel patches (GPL-2.0), the Share Tech Mono font (OFL 1.1) and what a folder's own licence file says.
