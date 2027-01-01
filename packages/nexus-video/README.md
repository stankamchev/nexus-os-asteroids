# nexus-video

Lets programs that use VA-API decode video on the phone's video chip. Brave needs no switches for it.

| File | What it does |
|---|---|
| `nexus-va.c` | The driver, installed as `/usr/lib/dri/msm_drv_video.so` (libva picks it by the name of the graphics driver). VP9 and H.264, 8 bit, no interlaced video. |
| `brave-youtube/` | Small Brave add-on, installed in `/usr/share/nexus/brave-youtube`: YouTube often sends AV1, which the chip cannot play; with this it sends VP9. Switched on by the line `--load-extension=/usr/share/nexus/brave-youtube` in `~/.config/brave-flags.conf`. |
| `test/all` | Checks that need no chip. |

H.264 needs `linux-nexus-asteroids` release 6 or later; on an older one only VP9 is offered.

`NEXUS_VA_DEBUG=1` prints what the driver does. Needs `linux-nexus-asteroids` with `qcom-iris` loaded; without it programs decode on the processor as before.
