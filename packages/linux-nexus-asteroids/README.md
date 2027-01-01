# linux-nexus-asteroids

The Nexus-OS kernel for the Nothing Phone (3a). It is built on a PC; nothing here writes to a phone.

    ./build            # kernel, modules, boot image -> ~/omamobile-kernel/nexus-result
    RESULT=~/omamobile-kernel/nexus-result makepkg -A   # package

| File | What it is |
|---|---|
| `0001-asteroids-hardware.patch` | Everything this phone needs on top of Linux 7.3-rc6 (commit 7ac3b99b38a0): screen, touch, cameras, sound, haptics, GPU, sleep |
| `0002-milos-cpu-memory-bandwidth.patch` | The memory fix: processors ask for memory and cache speed (tables from the Fairphone 6, same chip, with the DDR4 values) |
| `0003-milos-no-generic-cpufreq.patch` | With the speed tables in place, the generic CPU driver would also try to start; this keeps it out |
| `0004-asteroids-video-decoder.patch` | Turns on the video chip (iris, VPU 2.0, two pipes). Needs `vpu20_2v.mbn` from the phone's own vendor partition in `/usr/lib/firmware/updates/qcom/milos/nothing/asteroids/`; it is signed by Nothing and never shipped here |
| `0005-iris-output-settings-after-size-change.patch` | Video chip: a decoder that is kept open can change the picture size. Without it a browser stalls when a video switches quality |
| `0006-iris-pictures-in-decoding-order.patch` | Video chip: the standard setting "display delay 0", which hands out pictures in decoding order (number from the chip maker's driver in Nothing's published source). The H.264 half of `nexus-video` needs it |
| `config`, `config.stage1` | Kernel settings; settings of the small first stage. `CONFIG_DMABUF_DEBUG` must stay off in `config`: with it on, the graphics driver maps nothing of memory lent by another chip and video shows green |
| `boot/` | First-stage start script, device tree overlays for modem and sound (MIT, from omamobile-port, see `boot/LICENSE`) |

## Trying it

1. `./check-result` must end with `ALL OK`.
2. Install the package (adds modules next to the old ones, writes no partition).
3. With the owner's yes: restart to the boot loader and `fastboot boot boot_b.img`. This starts the kernel from the PC and writes nothing. A normal restart, or holding the power button, brings the old kernel back.
4. Only when that works, and with another yes: write `boot_b`.

## Rules

- The image is for `boot_b` only. Slot A is never touched.
- Writing `boot_b` and restarting need the owner's yes right before, every time.
- The start-up part lets only `userdata` and `boot_b` be written. All other partitions stay read-only.
- `bcm_mc0.sleep_floor = true` and the 1050 MHz GPU limit must stay.
- The old kernel's modules stay installed until the new kernel has proved itself, so the old image still works.

## Still from omamobile

The initramfs, busybox and kexec come from `omamobile-port/out/asteroids`. They are to be replaced by our own.
