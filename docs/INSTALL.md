# Installing Nexus-OS on a Nothing Phone (3a)

Nexus-OS is installed in the phone's own storage and starts without a computer. This page describes how that was done and tested. It is a procedure with checks, not a ready download: the system image is not published yet.

**This erases the phone's data, and a mistake can make the phone unusable.** It was tested on one phone only.

## How it is laid out

| Part of the phone | Used for |
|---|---|
| Slot A | The original Android system. Never written |
| `boot_b` | The Nexus-OS kernel and its small start-up part, 96 MiB |
| `userdata` | The Arch Linux ARM system and your files |
| Everything else | Locked read-only when the phone starts |

## The steps

Each step has to pass before the next one. Every step that writes needs the owner's yes right before it.

1. **Unlock the boot loader** and prove the way back: holding power must restart the phone, and power with volume down must reach the boot loader. Unlocking erases the phone.
2. **First start from the computer.** `fastboot boot` runs a small Linux from memory. It locks every partition read-only before anything else happens.
3. **Back up.** All partitions except `userdata` and `super`, with the partition tables. Checksums are compared between phone and computer. The modem's calibration data cannot be replaced, so an encrypted copy is also kept away from the computer.
4. **Collect the firmware** for graphics, Wi-Fi, sound, sensors and modem from the phone's own original system, and check every file. It is never shipped here.
5. **Build the system image**: Arch Linux ARM, Hyprland, the phone's packages and kernel modules. The firmware and the first user's settings are put into a local copy.
6. **Write the system** to `userdata`. It grows to fill the storage at the first start. The kernel still comes from the computer, so the boot partitions stay untouched.
7. **Compare the slots.** All 19 low-level firmware parts must carry the same anti-rollback number on both slots. Otherwise starting from slot B could lock the phone out.
8. **Trial start of the slot B image.** [`packages/linux-nexus-asteroids`](../packages/linux-nexus-asteroids) builds `boot_b.img` with the 96 MiB signature footer the boot loader asks for; without it the phone refuses slot B. `check-result` must end with `ALL OK`. Then `fastboot boot` starts it and writes nothing.
9. **Write `boot_b`**, make slot B active and restart. Only `userdata` and `boot_b` may be writable.
10. **Mark slot B as good** in the partition table, so the boot loader keeps using it. The old sectors are saved first.
11. **Unplug the cable and restart.** The phone has to come up by itself.

## Result on the test phone

All steps passed. The first full desktop ran on 27 December 2026, about seven hours after the work started. Since 28 December the phone starts from its own storage in about 11 seconds. Slot A and the modem's calibration data were unchanged afterwards.

The Nexus-OS packages were then installed on that system and replaced its first interface. The newer kernel in this repository has so far been started from the computer (step 8) and is not written to the phone yet.

## Going back

Hold volume down and power to reach the boot loader, then make slot A active again. The original system is still there; its data was erased in steps 1 and 6, so expect to set Android up again.

## Still missing for other people

- A system image with Nexus-OS in it from the start
- Our own scripts for the backup, the firmware, the slot check and marking the slot
- One program that runs all steps and stops when a check fails
