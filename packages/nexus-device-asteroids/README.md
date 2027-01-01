<!-- SPDX-License-Identifier: MIT -->
# nexus-device-asteroids

Device support package for the **Nothing Phone (3a)** (`asteroids`, Model
`A059`, Qualcomm Snapdragon 7s Gen 3 / `SM7635` / `milos`).

## What this package provides

- `reboot-to` and `reboot` wrapper: invokes `LINUX_REBOOT_CMD_RESTART2` so
  `reboot bootloader` enters Qualcomm ABL fastboot via `pmk8550` SDAM.
- USB CDC NCM networking (`172.16.42.1/24` at metric `900`, unmanaged by
  NetworkManager) and key-only `sshd`.
- UFS storage guard continuation (`10-nexus-storage.rules`): keeps
  `/dev/sda` inaccessible (`0000`) and hides all non-`userdata` partitions on
  `sda..sdf` from `udisks`.
- Hardware rules and autoloading (`50-asteroids-modules.conf`,
  `80-asteroids-gpu.rules`, `90-asteroids-wlan-mac.rules`,
  `90-asteroids-bt-addr.rules`, `nexus-bt-addr@.service`): Adreno 810
  devfreq capped at `1050 MHz` (avoiding the `1150 MHz` GMU/ACD throttling
  cliff), rear `white:torch` `video`-group permissions, ADSP `qcom-battmgr`
  battery/charging, WCN6750 Wi-Fi 6 (`ath11k_ahb` with deterministic
  locally-administered MAC fallback), and WCN6750 Bluetooth 5.4 (`hci_uart` /
  `btqca` with async static BD_ADDR setup).
- Qualcomm ADSP SSC sensors (`79-asteroids-iio-sensor-proxy.rules`,
  `10-asteroids-hexagonrpcd.conf`, `10-asteroids-sensors.conf`): attaches
  `hexagonrpcd` with a copy-up overlay (`-O /var/lib/hexagonrpc/asteroids`)
  against the device-local sensor tree at
  `/usr/share/qcom/milos/nothing/asteroids`, exposing accelerometer, gyroscope,
  ambient light, proximity, magnetometer, and compass through `iio-sensor-proxy`.
- Adreno 810 session environment
  (`/usr/share/uwsm/env.d/20-nexus-asteroids-graphics`): GTK4, Qt6 Quick and
  Chromium on Turnip Vulkan. Never exports `FD_MESA_DEBUG=gmem` globally.
- Camera regulator retry (`asteroids-camera-power`,
  `nexus-asteroids-camera-power.service`): binds a WL28681 again if its probe
  timed out at boot, which otherwise disables all four cameras.
- Guarded Qualcomm SM7635 cellular modem runtime (`asteroids-modem`,
  `nexus-asteroids-{rmtfs,tqftpserv,modem}.service`,
  `10-asteroids-modemmanager.conf`): strictly gated on owner-staged read-only
  EFS copies under `/var/lib/nexus/modem-efs/`, verifies live UFS NV
  partitions are `ro=1`, probes IPA v5.2 before starting MPSS with
  `recovery=disabled` (no `ExecStop`), and runs `rmtfs -r` so every modem write
  stays in RAM.
- VoLTE call audio, Acoustic Echo Cancellation, and sleep recovery
  (`HiFi.conf`, `echo-cancel.conf`, `asteroids-call-audio`,
  `nexus-asteroids-call-audio.service`, `nexus-asteroids-ims-sleep`,
  `90-asteroids-imsd`): switches `Earpiece` calls to the bottom chin mic
  (`AMIC3`/`SWR_MIC4`) with the top earpiece-adjacent mic (`ADC1`) muted even
  across `Off -> Earpiece` transitions; runs PipeWire WebRTC AEC3
  (`echo-cancel-source` at `priority.session = 1900`, above raw ALSA `1728` and
  below Bluetooth HFP `2010`); exposes `org.mobian_project.CallAudio` so
  `omaphone`'s Speakerphone and Mute buttons work natively; and preserves
  `imsd` across `s2idle` when `qmapmux0.1` stays up while ensuring VoLTE
  restarts cleanly on wake even with mobile data off.
- Camera GPU SoftISP (`60-asteroids-dma-heap.rules`, `10-asteroids-camera.conf`,
  `/usr/local/bin/omacam`): enables DMA-BUF heap permissions and scoped Zink +
  EGL readback for `libcamera` SoftISP and `omacam`.
- SM7635 MPSS QMI LOC GNSS (`gnss/*`): on-demand socket-activated NMEA 0183
  bridge (`sm7635-gnss-nmea`), `nexus-gnss` CLI, polkit rule, and GeoClue
  config.

## Origin

Based on omamobile's device package for this phone (MIT, see `LICENSE`).
`omaphone`, `omamessages`, `omatel-agent` and `omacam` are still separate
omamobile programs, used until Nexus-OS has its own.
