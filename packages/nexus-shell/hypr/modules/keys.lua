-- What the power and volume keys mean. Hyprland calls this for every press and
-- release in order, so two keys at once cannot overtake each other.
--   power, short: screen off and lock, or wake    power, held: power menu
--   volume down: quieter                          both, in any order: screenshot
-- act(what) does the work; after(ms, fn) calls fn later.
return function(act, after)
  local power, volume = false, false
  local used, chord = false, false   -- this power press did something; volume is part of a screenshot
  local waiting                      -- a volume press that may still become a screenshot
  local press, hold = 0, 0           -- number of the newest press, so that old timers do nothing
  local function shot() used, chord, waiting = true, true, nil; act("screenshot") end
  local k = {}
  function k.power_down()
    power, used, press = true, false, press + 1
    if volume and not chord then return shot() end
    local p = press
    after(600, function() if power and not used and press == p then used = true; act("menu") end end)
  end
  function k.power_up()
    if power and not used then act("power") end
    power = false
  end
  function k.volume_down()           -- again and again while it is held
    local first = not volume
    volume, hold = true, hold + 1
    local h = hold
    -- A lost release must not leave the key held for ever.
    after(2000, function() if hold == h then volume, chord = false, false end end)
    if chord then return end
    if power then if not used then shot() end return end
    if not first then return act("quieter") end
    -- Nobody presses two keys at the same instant: give power a moment to follow.
    waiting = h
    after(150, function() if waiting == h then waiting = nil; act("quieter") end end)
  end
  function k.volume_up()
    if waiting then waiting = nil; act("quieter") end
    volume, chord, hold = false, false, hold + 1
  end
  return k
end
