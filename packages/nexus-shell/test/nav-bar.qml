    }
  }
  // The second half of test/nav-bar's shell.qml: what is pressed, and what must come of it.
  TestEvent { id: finger }
  readonly property var buttons: bar.children[0].children.filter(c => c.code !== undefined)
  function press(b) { finger.mousePress(b, b.width / 2, b.height / 2, Qt.LeftButton, Qt.NoModifier, 0) }
  function release(b) { finger.mouseRelease(b, b.width / 2, b.height / 2, Qt.LeftButton, Qt.NoModifier, 0) }
  // Orders reach the made-up Hyprland one after the other. Its answer to this one means
  // that everything before it has happened, so nothing here has to guess a time.
  property int asked: 0
  property int ready: 0
  function order(s) { Hyprland.dispatch("test:" + s + "#" + ++asked) }
  property var sent: [] // the workspaces that came to the front
  Connections {
    target: Hyprland
    function onRawEvent(e) {
      if (e.name === "workspacev2") root.sent.push(+e.data.split(",")[0])
      if (e.name === "testready") root.ready = +e.data
    }
  }
  // Workspaces as "1,3,5@3": the open ones, and the one in front (a special one is never in front)
  function at(s) {
    const [open, front] = s.split("@"), now = Hyprland.focusedWorkspace, sorted = l => l.sort((a, b) => a - b).join()
    return (+front > 0 ? now !== null && now.id === +front : !now || now.id < 0) && sorted(Hyprland.workspaces.values.map(w => w.id)) === sorted(open.split(",").map(Number))
  }

  readonly property int left: 0
  readonly property int pill: 1
  readonly property int right: 2
  // Name, workspaces, button, the workspace that must come to the front (0: none),
  // and if needed: what to do before the press, what must be true after it, hold the button
  readonly property var steps: [
    ["only home, left", "1@1", left, 0], ["only home, right", "1@1", right, 0],
    ["gaps, right", "1,3,5@1", right, 3], ["gaps, right again", "1,3,5@3", right, 5], ["around to the right", "1,3,5@5", right, 1],
    ["around to the left", "1,3,5@1", left, 5], ["gaps, left again", "1,3,5@5", left, 3], ["gaps, left to home", "1,3,5@3", left, 1],
    ["ten comes after two", "1,2,10@2", right, 10], ["out of order, right", "10,2,1@2", right, 10], ["out of order, left", "10,2,1@2", left, 1],
    ["home was forgotten, left", "3,5@3", left, 1], ["home was forgotten, right", "3,5@5", right, 1],
    ["special ones do not count", "-98,1,4@1", left, 4], ["from a special one, right", "-98,1,4,6@-98", right, 4], ["from a special one, left", "-98,1,4,6@-98", left, 6],
    ["the pill goes home", "1,3@3", pill, 1],
    ["sheets close, right", "1@1", right, 0, () => sheets.forEach(s => s.open = true), shut],
    ["sheets close, left", "1@1", left, 0, () => sheets.forEach(s => s.open = true), shut],
    ["sheets close before a step", "1,3@1", right, 3, () => sheets.forEach(s => s.open = true), shut],
    ["locked, left", "1,3@3", left, 0, () => Sys.locked = shade.open = true, () => shade.open],
    ["locked, right", "1,3@3", right, 0, null, () => shade.open],
    ["hold left closes the app", "1,3@3", left, 0, () => Sys.locked = shade.open = false, () => closedApp === 1, true],
    ["hold the pill: recent apps", "1,3@3", pill, 0, null, () => recents.open, true],
    ["the pill at home: all apps", "1,3@1", pill, 0, () => recents.open = false, () => launcher.open]
  ]
  property int step_: 0
  property int part: 0
  property double since: 0
  property bool over: false
  function end(say) { over = true; console.log(say); Qt.exit(0) }
  function next(p) { part = p; since = Date.now() }
  Timer {
    interval: 20; repeat: true; running: !root.over
    onTriggered: {
      const s = root.steps[root.step_], b = s ? root.buttons[s[2]] : null
      if (!s) { root.end("NAV BAR DONE"); return }
      if (root.part > 0 && Date.now() - root.since > 4000) { root.end("FAILED: " + s[0] + ": " + (root.part === 1 ? "workspaces never became " + s[1] : "no answer")); return }
      if (root.part === 0) {
        if (!Hyprland.focusedWorkspace && root.step_ === 0) return // not connected yet
        const codes = root.buttons.map(b => b.code.toString(16)).join()
        if (codes !== "f0141,0,f0142") { root.end("FAILED: buttons are " + codes); return }
        root.order(s[1]); root.next(1)
      } else if (root.part === 1) {
        if (root.ready !== root.asked || !root.at(s[1])) return
        if (s[4]) s[4]()
        root.sent = []; root.press(b); root.next(2)
      } else if (root.part === 2) {
        if (s[6] && Date.now() - root.since < 1000) return
        root.release(b); root.order(""); root.next(3)
      } else if (root.ready === root.asked) {
        if (root.sent.join() !== (s[3] ? "" + s[3] : "")) root.end("FAILED: " + s[0] + ": went to [" + root.sent + "], not " + s[3])
        else if (s[5] && !s[5]()) root.end("FAILED: " + s[0])
        else { console.log("STEP " + s[0]); root.part = 0; root.step_++ }
      }
    }
  }
}
