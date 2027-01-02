# nexus-shell

The phone session of Nexus-OS: a Hyprland configuration in Lua and a touch interface written in Quickshell (QML).

| Folder | What it is |
|---|---|
| `shell/` | Home, lock screen, quick settings and notifications, calls, agent screen, alarms, charging |
| `hypr/` | Hyprland settings: windows, gestures, keys, look |
| `bin/` | Small commands the interface uses, such as `nexus-toggle`, `nexus-key` and `nexus-agent` |
| `assets/` | Wallpaper, keyboard layouts and style, terminal settings |
| `session/`, `systemd/` | Login session, lock and start-up |
| `test/` | `test/all` runs the checks, with a made-up phone for calls; `SHOTS=FOLDER test/screens` keeps pictures of the screens |

Three programs are optional, and the interface shows their parts only when they are installed: `nexus-do` (simple orders, spoken or typed; anything else goes to the AI agent), `nexus-alarm` (tap the clock in the quick settings) and `nexus-charge` (tap the battery there).

Words that were spoken on the agent screen are sent by themselves after two seconds; a touch stops that. Typed ones need Enter. Nothing that `nexus-do` asks about happens without APPROVE.
