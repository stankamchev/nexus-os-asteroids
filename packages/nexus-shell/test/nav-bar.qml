    }
  }
  // The second half of test/nav-bar's shell.qml: what is pressed, and what must come of it.
  TestEvent { id: finger }
  readonly property var buttons: bar.children[0].children.filter(c => c.code !== undefined)
  function press(n, ms) { const b = buttons[n]; finger.mousePress(b, b.width / 2, b.height / 2, Qt.LeftButton, Qt.NoModifier, 0); lift.button = b; lift.interval = ms; lift.start() }
  Timer { id: lift; property Item button; onTriggered: finger.mouseRelease(button, button.width / 2, button.height / 2, Qt.LeftButton, Qt.NoModifier, 0) }
  function tap(n) { press(n, 20) }
  function hold(n) { press(n, 1000) }
  // Workspaces as "1,3,5@3": the open ones, and the one in front
  function set(s) { Hyprland.dispatch("test:" + s) }
  function at(s) { const p = s.split("@"); return Hyprland.focusedWorkspace && Hyprland.focusedWorkspace.id === +p[1] && Hyprland.workspaces.values.map(w => w.id).sort((a, b) => a - b).join() === p[0] }
  property var sent: []
  Connections { target: Hyprland; function onRawEvent(e) { if (e.name === "workspacev2") root.sent.push(+e.data.split(",")[0]) } }

  // What to do first, the press, and the workspace that must come to the front (0: nothing may be sent)
  readonly property int left: 0
  readonly property int pill: 1
  readonly property int right: 2
  readonly property var steps: [
    ["only home, left", "1@1", left, 0], ["only home, right", "1@1", right, 0],
    ["gaps, right", "1,3,5@1", right, 3], ["gaps, right again", "1,3,5@3", right, 5], ["around to the right", "1,3,5@5", right, 1],
    ["around to the left", "1,3,5@1", left, 5], ["gaps, left again", "1,3,5@5", left, 3], ["gaps, left to home", "1,3,5@3", left, 1],
    ["ten comes after two", "1,2,10@2", right, 10], ["home was forgotten, left", "3,5@3", left, 1], ["home was forgotten, right", "3,5@5", right, 1],
    ["special ones do not count", "-98,1,4@1", left, 4], ["from a special one, right", "-98,1,4,6@-98", right, 4], ["from a special one, left", "-98,1,4,6@-98", left, 6],
    ["the pill goes home", "1,3@3", pill, 1]
  ]
  property int step_: -1
  property int part: 0
  property double since: 0
  function fail(why) { console.log("FAILED: " + (steps[step_] ? steps[step_][0] : "last checks") + ": " + why); Qt.exit(1) }
  function check() {
    if (buttons.map(b => b.code.toString(16)).join() !== "f0141,0,f0142") fail("buttons are " + buttons.map(b => b.code.toString(16)))
  }
  // Checks without a workspace change, one after the other: do, then what must be true after the press
  readonly property var others: [
    ["sheets close, one screen", () => { set("1@1"); sheets.forEach(s => s.open = true); tap(right) }, () => shut()],
    ["sheets close, left", () => { sheets.forEach(s => s.open = true); tap(left) }, () => shut()],
    ["locked", () => { set("1,3@3"); Sys.locked = true; shade.open = true; sent = []; tap(left) }, () => shade.open && sent.filter(i => i !== 3).length === 0],
    ["locked, right", () => tap(right), () => shade.open && sent.filter(i => i !== 3).length === 0],
    ["hold left closes the app", () => { Sys.locked = false; shade.open = false; hold(left) }, () => closedApp === 1 && at("1,3@3")],
    ["hold the pill: recent apps", () => hold(pill), () => recents.open && at("1,3@3")],
    ["the pill at home: all apps", () => { recents.open = false; set("1,3@1"); tap(pill) }, () => launcher.open && at("1,3@1")]
  ]
  Timer {
    interval: 50; repeat: true; running: true
    onTriggered: {
      const s = root.steps[root.step_]
      if (root.step_ < 0) { root.check(); root.step_ = 0; return }
      if (s) {
        if (root.part === 0) { root.set(s[1]); root.since = Date.now(); root.part = 1 }
        else if (root.part === 1) {
          if (root.at(s[1]) || (s[1].endsWith("-98") && Date.now() - root.since > 300 && !(Hyprland.focusedWorkspace && Hyprland.focusedWorkspace.id > 0))) { root.sent = []; root.since = Date.now(); root.part = 2; root.tap(s[2]) }
          else if (Date.now() - root.since > 3000) root.fail("workspaces never became " + s[1])
        } else if (Date.now() - root.since > 250) {
          if (root.sent.join() !== (s[3] ? "" + s[3] : "")) { root.fail("went to [" + root.sent + "], not " + s[3]); return }
          console.log("STEP " + s[0]); root.part = 0; root.step_++
        }
        return
      }
      const o = root.others[root.step_ - root.steps.length]
      if (!o) { console.log("NAV BAR DONE"); Qt.exit(0); return }
      if (root.part === 0) { o[1](); root.since = Date.now(); root.part = 1 }
      else if (Date.now() - root.since > (o[0].startsWith("hold") ? 1200 : 250)) { if (!o[2]()) { console.log("FAILED: " + o[0]); Qt.exit(1); return } console.log("STEP " + o[0]); root.part = 0; root.step_++ }
    }
  }
}
