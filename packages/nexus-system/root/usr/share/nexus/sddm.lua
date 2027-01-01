-- SPDX-License-Identifier: MIT
-- Compositor for SDDM's own login screen (seen only when autologin is off)
hl.monitor({ output = "DSI-1", mode = "1080x2392@120", position = "0x0", scale = "2.666667" })
hl.config({ misc = { disable_hyprland_logo = true, disable_splash_rendering = true }, animations = { enabled = false } })
