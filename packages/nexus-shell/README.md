# nexus-shell

The phone session of Nexus-OS: a Hyprland configuration in Lua and a touch interface written in Quickshell (QML).

| Folder | What it is |
|---|---|
| `shell/` | Home, lock screen, quick settings and notifications, calls, agent screen |
| `hypr/` | Hyprland settings: windows, gestures, keys, look |
| `bin/` | Small commands the interface uses, such as `nexus-toggle`, `nexus-key` and `nexus-agent` |
| `assets/` | Wallpaper, keyboard layouts and style, terminal settings |
| `session/`, `systemd/` | Login session, lock and start-up |
| `test/` | `test/all` runs the checks, with a made-up phone for calls |

Parts are based on omamobile and Omarchy (MIT), see `LICENSE` and `LICENSE.omarchy`.
