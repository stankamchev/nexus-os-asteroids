# linux-nexus-asteroids

The Nexus-OS kernel for the Nothing Phone (3a). It is built on a PC; nothing here writes to a phone.

    KERNEL_BASE=~/kernel ./build                  # kernel, modules, boot image -> ~/kernel/nexus2-result
    KERNEL_BASE=~/kernel ./check-result           # must end with ALL OK
    RESULT=~/kernel/nexus2-result makepkg -A      # package

The name of the version (`nexus2`) stands in `config` as `CONFIG_LOCALVERSION`; the folders follow it, so an older kernel is never overwritten. `PKGBUILD` and `check-result` have it too. **Every change of a setting that changes kernel structures needs a new name**: `CONFIG_MODVERSIONS` is off, modules are matched by the name alone. nexus1 can be built from the git history.

| File | What it is |
|---|---|
| `0001-asteroids-hardware.patch` | Everything this phone needs on top of Linux 7.3-rc6 (commit 7ac3b99b38a0): screen, touch, cameras, sound, haptics, GPU, sleep |
| `0002-milos-cpu-memory-bandwidth.patch` | The memory fix: processors ask for memory and cache speed (tables from the Fairphone 6, same chip, with the DDR4 values) |
| `0003-milos-no-generic-cpufreq.patch` | With the speed tables in place, the generic CPU driver would also try to start; this keeps it out |
| `0004-asteroids-video-decoder.patch` | Turns on the video chip (iris, VPU 2.0, two pipes). Needs `vpu20_2v.mbn` from the phone's own vendor partition in `/usr/lib/firmware/updates/qcom/milos/nothing/asteroids/`; it is signed by Nothing and never shipped here |
| `0005-iris-output-settings-after-size-change.patch` | Video chip: a decoder that is kept open can change the picture size. Without it a browser stalls when a video switches quality |
| `0006-iris-pictures-in-decoding-order.patch` | Video chip: the standard setting "display delay 0", which hands out pictures in decoding order (number from the chip maker's driver in Nothing's published source). The H.264 half of `nexus-video` needs it |
| `config`, `config.stage1` | Kernel settings; settings of the small first stage. `CONFIG_DMABUF_DEBUG` must stay off in `config`: with it on, the graphics driver maps nothing of memory lent by another chip and video shows green |
| `linux-nexus-asteroids.install` | Keeps the modules of the running kernel when the package is replaced. Without it the phone would have no modem and no Wi-Fi after a normal restart into the old kernel |
| `test/` | `keeps-old-drivers` runs on the PC; the two video programs need the phone |
| `boot/` | First-stage start script, device tree overlays for modem and sound (MIT, see `boot/LICENSE`) |

## What is new in nexus2

Meant for a phone with much to do at once. Nothing of it makes one program alone faster, and nothing is measured on the phone yet (`tools/measure-phone`).

| Setting | Why |
|---|---|
| `LRU_GEN` (MGLRU), on | Chooses better which memory to compress when many apps are open. Nothing to gain while several GB are free. Off while running: `echo n > /sys/kernel/mm/lru_gen/enabled` |
| `UCLAMP_TASK`, `UCLAMP_TASK_GROUP` | Groups of programs can get a lowest and a highest speed. Does nothing by itself: needs the package `nexus-boost` |
| `CFS_BANDWIDTH` | systemd's `CPUQuota=` works. No cost while nobody uses it |
| `CPU_IDLE_GOV_TEO` | A second way to choose how deep a core sleeps. `menu` stays the default; try it with `echo teo > /sys/devices/system/cpu/cpuidle/current_governor` |

Looked at and left out:

| Setting | Why not |
|---|---|
| Huge pages only on request (`madvise`) | Can be switched while running (`/sys/kernel/mm/transparent_hugepage/enabled`), so it needs no kernel. Saves memory, of which there is enough, and may make starting apps slower. Measure first |
| Audit off | It costs a little on every system call, but it is the log of who did what. That is the owner's decision, and `Audit=no` for journald does it without a kernel |
| `BPF_LSM` | Not nearly free: on arm64 it needs function tracing (an empty slot in every kernel function) and BTF, which needs full debug information and keeps several MB in memory. Locking the phone down can start with what is there: Landlock, and systemd's `IPAddressDeny=`, `DeviceAllow=`, `ProtectSystem=` |
| ThinLTO, `-O3` | LTO: little to expect, a longer build, and every line of the kernel translated anew, so everything has to be proved again. If ever, alone and as a step of its own. `-O3`: larger code, usually no gain in a kernel |
| `HZ=1000`, another preemption mode, fewer cores in `NR_CPUS`, no NUMA | Already fully preemptible with exact timers; the rest only looks good |

## Trying it

1. `./check-result` must end with `ALL OK`.
2. Install the package (the running kernel's modules stay, no partition is written).
3. With the owner's yes: restart to the boot loader and `fastboot boot boot_b.img`. This starts the kernel from the PC and writes nothing. A normal restart, or holding the power button, brings the old kernel back.
4. Only when that works, and with another yes: write `boot_b`.

## Rules

- The image is for `boot_b` only. Slot A is never touched.
- Writing `boot_b` and restarting need the owner's yes right before, every time.
- The start-up part lets only `userdata` and `boot_b` be written. All other partitions stay read-only.
- `bcm_mc0.sleep_floor = true` and the 1050 MHz GPU limit must stay.
- The old kernel's modules stay installed until the new kernel has proved itself, so the old image still works. After that, delete `/usr/lib/modules/7.3.0-rc6-nexus1` by hand.

## Still to do

The initramfs, busybox and kexec come from an earlier build (`OLD_OUT` in `build`). They are to be replaced by our own.
