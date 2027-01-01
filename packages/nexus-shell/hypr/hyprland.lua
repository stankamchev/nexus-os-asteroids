-- SPDX-License-Identifier: MIT
-- Nexus-OS session. Your own changes go in ~/.config/nexus/hypr.lua, loaded last.
local root = os.getenv("NEXUS_HYPR") or "/usr/share/nexus/hypr"
package.path = root .. "/?.lua;" .. package.path

for _, name in ipairs({ "env", "monitors", "theme", "rules", "binds", "autostart" }) do
  package.loaded["modules." .. name] = nil
  local ok, err = pcall(require, "modules." .. name)
  if not ok then print("[nexus] " .. name .. ": " .. tostring(err)) end
end

local user = (os.getenv("HOME") or "") .. "/.config/nexus/hypr.lua"
local f = io.open(user, "r")
if f then
  f:close()
  local ok, err = pcall(dofile, user)
  if not ok then print("[nexus] " .. user .. ": " .. tostring(err)) end
end
