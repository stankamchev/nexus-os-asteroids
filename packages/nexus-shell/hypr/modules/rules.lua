-- Every app fills the screen between the bar and the keyboard.
hl.window_rule({ match = { class = ".*" }, float = false, maximize = true })
-- Dialogs keep their size, centred and never larger than the screen.
hl.window_rule({
  match = { modal = true },
  maximize = false, float = true, center = true,
  max_size = { "(monitor_w)", "(monitor_h)" },
})
-- Hyprland 0.57 otherwise offers only formats a display plane can scan out.
hl.config({ quirks = { skip_non_kms_dmabuf_formats = false } })
-- Only sheets that open over other things: any live blur halves the frame rate.
-- Home and bar draw a blurred wallpaper themselves (Backdrop.qml); agent is opaque.
hl.layer_rule({ match = { namespace = "^nexus-(shade|launcher|recents|power|detail)$" }, blur = true, ignore_alpha = 0.2 })
-- The keyboard must reach the lock screen for passwords that are not digits.
hl.layer_rule({ match = { namespace = "^osk$" }, above_lock = 2 })
-- Workspace 1 is the home screen: anything that opens there moves to a screen
-- of its own, so home and back always lead somewhere.
hl.on("window.open", function(w)
  if w and w.workspace and w.workspace.id == 1 then
    hl.dispatch(hl.dsp.window.move({ workspace = "emptynm", window = "address:" .. w.address, follow = true }))
  end
end)
