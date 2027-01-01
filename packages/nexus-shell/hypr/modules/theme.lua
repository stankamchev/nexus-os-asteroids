hl.config({
  general = { gaps_in = 0, gaps_out = 0, border_size = 0 },
  decoration = {
    rounding = 0,
    shadow = { enabled = false },
    blur = { enabled = true, size = 6, passes = 2 },
  },
  misc = {
    disable_hyprland_logo = true,
    disable_splash_rendering = true,
    disable_watchdog_warning = true, -- nexus-device-asteroids has its own
    background_color = "rgb(161718)",
    vrr = 0,
    -- The power key wakes the screen; a brush of the glass does not.
    key_press_enables_dpms = false,
    mouse_move_enables_dpms = false,
    exit_window_retains_fullscreen = true,
    -- If the shell restarts while locked, it may take the lock over again.
    allow_session_lock_restore = true,
  },
  cursor = { invisible = true, hide_on_touch = true },
  xwayland = { force_zero_scaling = true },
})
hl.curve("nexusOut", { type = "bezier", points = { { 0.23, 1 }, { 0.32, 1 } } })
hl.animation({ leaf = "workspaces", enabled = true, speed = 2, bezier = "nexusOut", style = "fade" })
hl.animation({ leaf = "windows", enabled = true, speed = 2, bezier = "nexusOut" })
