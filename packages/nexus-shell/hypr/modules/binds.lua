-- On-screen keyboards share key codes with the hardware keys; ignore them.
local hw = { inclusive = false, list = { "hl-virtual-keyboard-squeekboard" } }
local function key(name, action, opts)
  opts = opts or {}
  opts.locked, opts.device = true, hw
  hl.bind(name, action, opts)
end
package.loaded["modules.keys"] = nil   -- read it again on a reload
local keys = require("modules.keys")(
  function(what) hl.exec_cmd("nexus-key " .. what) end,
  function(ms, fn) hl.timer(fn, { timeout = ms, type = "oneshot" }) end)
key("XF86PowerOff", keys.power_down)
key("XF86PowerOff", keys.power_up, { release = true })
key("XF86AudioLowerVolume", keys.volume_down, { repeating = true })
key("XF86AudioLowerVolume", keys.volume_up, { release = true })
key("XF86AudioRaiseVolume", hl.dsp.exec_cmd("nexus-key louder"), { repeating = true })
-- The Essential Key reports itself as SUPER. Only the phone's own buttons: on a
-- keyboard SUPER stays what it is.
hl.bind("Super_L", hl.dsp.exec_cmd("nexus-key assist"), { device = { inclusive = true, list = { "gpio-keys" } } })
-- For a USB or Bluetooth keyboard
hl.bind("SUPER + Return", hl.dsp.exec_cmd("foot"))
hl.bind("SUPER + W", hl.dsp.window.close())
hl.bind("SUPER + Space", hl.dsp.exec_cmd("nexus-ipc launcher"))
hl.bind("SUPER + L", hl.dsp.exec_cmd("nexus-ipc lock"))
-- The keyboard's action row
hl.bind("XF86MediaLanguageMenu", hl.dsp.exec_cmd("nexus-osk next"), { locked = true })
hl.bind("XF86Keyboard", hl.dsp.exec_cmd("nexus-osk hide"), { locked = true })
hl.bind("XF86Paste", hl.dsp.exec_cmd("nexus-osk paste"))
hl.bind("XF86Dictate", hl.dsp.exec_cmd("voxtype record toggle"))
