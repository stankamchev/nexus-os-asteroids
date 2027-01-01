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

1. **Back up.** All partitions except `userdata` and `super`, with the partition tables. Checksums are compared between phone and computer. The modem's calibration data cannot be replaced, so a copy is also kept away from the computer.
2. **Compare the slots.** Both slots must accept the same firmware versions, otherwise starting from slot B can lock the phone out.
3. **Build the image.** [`packages/linux-nexus-asteroids`](../packages/linux-nexus-asteroids) builds `boot_b.img`, with the signature footer that the boot loader asks for. Without that footer the phone refuses slot B. `check-result` must end with `ALL OK`.
4. **Write the system** to `userdata`. It grows to fill the storage at the first start.
5. **Trial start.** `fastboot boot` starts the image from the computer and writes nothing. Screen, touch, network and sound must work, and no other partition may be writable.
6. **Write `boot_b`**, make slot B active and restart.
7. **Mark slot B as good**, so the boot loader keeps using it.
8. **Unplug the cable and restart.** The phone has to come up by itself.

## Result on the test phone

All eight steps passed on 27 and 28 December 2026. The phone starts from its own storage in about 11 seconds. Slot A and the modem's calibration data were unchanged afterwards.

The Nexus-OS packages were then installed on that system and replaced its first interface. The newer kernel in this repository has so far been started from the computer (step 5) and is not written to the phone yet.

## Going back

Hold volume down and power to reach the boot loader, then make slot A active again. The original system is still there; its data was erased in step 4, so expect to set Android up again.

## Still missing for other people

- A system image with Nexus-OS in it from the start
- The scripts for the backup, the slot check and marking the slot, cleaned up for this repository
- One program that runs all steps and stops when a check fails
