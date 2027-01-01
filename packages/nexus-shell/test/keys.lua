-- The key logic on a simulated clock: {ms, event} ... and what must come out.
local make = dofile("hypr/modules/keys.lua")
local bad, n = 0, 0
local function case(name, want, events)
  local now, timers, got = 0, {}, {}
  local k = make(function(w) got[#got + 1] = w end, function(ms, fn) timers[#timers + 1] = { at = now + ms, fn = fn } end)
  local function run(to)
    while true do
      local b; for i, t in ipairs(timers) do if t.at <= to and (not b or t.at < timers[b].at) then b = i end end
      if not b then break end
      local t = table.remove(timers, b); now = t.at; t.fn()
    end
    now = to
  end
  for _, e in ipairs(events) do run(e[1]); k[e[2]]() end
  run(now + 5000); n = n + 1
  local g = table.concat(got, " ")
  if g ~= want then bad = bad + 1; print(("WRONG %s: wanted '%s', got '%s'"):format(name, want, g)) end
end
local P, p, V, v = "power_down", "power_up", "volume_down", "volume_up"
case("short press", "power", { { 0, P }, { 120, p } })
case("held", "menu", { { 0, P }, { 1500, p } })
case("volume tapped", "quieter", { { 0, V }, { 60, v } })
case("volume pressed", "quieter", { { 0, V }, { 400, v } })
case("volume held", "quieter quieter quieter", { { 0, V }, { 600, V }, { 640, V }, { 660, v } })
case("power, then volume", "screenshot", { { 0, P }, { 200, V }, { 900, v }, { 950, p } })
case("volume, then power", "screenshot", { { 0, V }, { 80, P }, { 900, p }, { 950, v } })
case("same instant", "screenshot", { { 0, V }, { 0, P }, { 300, v }, { 300, p } })
case("same instant, power first", "screenshot", { { 0, P }, { 0, V }, { 300, p }, { 300, v } })
case("volume, power later", "quieter screenshot", { { 0, V }, { 400, P }, { 800, p }, { 850, v } })
case("held together for long", "screenshot", { { 0, V }, { 50, P }, { 600, V }, { 640, V }, { 1400, V }, { 1500, p }, { 1540, V }, { 1600, v } })
case("two pictures", "screenshot screenshot", { { 0, V }, { 30, P }, { 300, p }, { 310, v }, { 700, P }, { 730, V }, { 900, v }, { 910, p } })
case("press after a picture", "screenshot power", { { 0, V }, { 30, P }, { 300, p }, { 310, v }, { 600, P }, { 700, p } })
case("two short presses", "power power", { { 0, P }, { 100, p }, { 400, P }, { 500, p } })
case("volume release lost", "quieter power", { { 0, V }, { 3000, P }, { 3100, p } })
case("menu, then volume", "menu", { { 0, P }, { 800, V }, { 900, v }, { 1000, p } })
print(("buttons: %d of %d passed"):format(n - bad, n)); os.exit(bad == 0 and 0 or 1)
