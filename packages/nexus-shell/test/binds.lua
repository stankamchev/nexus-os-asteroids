-- Which keys do what on which keyboard: binds.lua with a made-up Hyprland that writes them down.
local binds = {}
hl = { dsp = { exec_cmd = function(c) return c end, window = { close = function() return "close" end } },
  exec_cmd = function() end, timer = function() end,
  bind = function(key, action, opts) binds[#binds + 1] = { key = key, action = action, opts = opts or {} } end }
package.path = "hypr/?.lua;" .. package.path
dofile("hypr/modules/binds.lua")
local function check(ok, what) if not ok then print("FAIL: binds: " .. what); os.exit(1) end end
local function find(key) local l = {}; for _, b in ipairs(binds) do if b.key:lower() == key:lower() then l[#l + 1] = b end end; return l end
local assist = find("Super_L")
check(#assist == 1 and assist[1].action == "nexus-key assist", "the Essential Key must call nexus-key assist, once")
local o = assist[1].opts
check(o.device and o.device.inclusive == true and #o.device.list == 1 and o.device.list[1] == "gpio-keys", "the Essential Key must be bound on the phone's own buttons only")
check(not o.locked and not o.release and not o.repeating, "the Essential Key: one call for each press, none while locked")
for key, action in pairs({ ["SUPER + Return"] = "foot", ["SUPER + W"] = "close", ["SUPER + Space"] = "nexus-ipc launcher", ["SUPER + L"] = "nexus-ipc lock" }) do
  local b = find(key)
  check(#b == 1 and b[1].action == action and not b[1].opts.device, key .. " must still work on a keyboard")
end
print("binds: ok")
