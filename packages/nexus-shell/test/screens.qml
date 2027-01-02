// Goes through the screens like a user: real presses, and every step has to come true.
import QtQuick
import QtTest
import Quickshell
import Quickshell.Io

ShellRoot {
  id: root
  readonly property string t: Quickshell.env("T")
  property string now: "" // which screen is shown
  property int left: 0
  property bool keys: false   // the keyboard takes its part
  property bool turned: false // the phone lies on its side
  FloatingWindow {
    implicitWidth: 897; implicitHeight: 897; color: Theme.base
    Rectangle {
      id: stage
      width: root.turned ? 897 : 405; height: root.turned ? 405 : 897; color: Theme.base
      AgentView {
        id: agent
        visible: root.now === "agent"; live: visible; y: 44; width: 405; height: root.keys ? 529 : 819
        onLeave: { root.left++; root.now = "" }
      }
      Loader { id: page; x: 14; y: 102; width: 377; height: root.keys ? 461 : 751; source: ({ alarm: "AlarmPage.qml", battery: "BatteryPage.qml" })[root.now] || "" }
      Label { visible: page.item !== null; x: 18; y: 74; width: 369; color: Theme.amber; text: page.item ? page.item.note : "" }
      Loader { id: bell; width: root.turned ? 897 : 405; height: root.turned ? 405 : 897; active: Alarms.up; sourceComponent: AlarmView {} }
    }
  }
  TestEvent { id: finger }
  Process { id: sh; function go(c) { command = ["sh", "-c", "cd $T; " + c]; running = true } }
  FileView { id: calls; path: root.t + "/calls"; watchChanges: true; blockLoading: true; onFileChanged: reload() }
  function called(x) { return calls.text().includes(x) }
  function find(x, name) { if (!x) return null; if (x.objectName === name && x.visible) return x; for (const c of x.children) { const f = find(c, name); if (f) return f } return null }
  function at(name) { return find(agent.visible ? agent : bell.item || page.item, name) }
  function tap(name) { const i = at(name); if (!i) { console.log("FAILED: nothing to tap: " + name); return } finger.mouseClick(i, i.width / 2, i.height / 2, Qt.LeftButton, Qt.NoModifier, 0) }
  function text(name) { const i = at(name); return i ? i.text : "" }
  function type(s) { agent.input.insert(agent.input.length, s) }
  function order(s) { agent.input.text = s; agent.input.accepted() }
  function can(s) { Sys.sw = Object.assign({}, Sys.sw, { can: s }); sh.go("echo '" + s + "' > can") }
  function charge(o) { sh.go("mkdir -p sys/nexus-charge; echo '" + JSON.stringify(Object.assign({ limit: 80, auto: true, plugged: true, percent: 76, goal: 80, why: "alarm", full_at: null, obeys: true, text: "Waits at 80%. Full by 06:30, before the 07:00 alarm." }, o)) + "' > sys/nexus-charge/new; mv sys/nexus-charge/new sys/nexus-charge/state.json") }
  function ring(o) { sh.go("mkdir -p sys/nexus-alarm; echo '" + JSON.stringify(o) + "' > sys/nexus-alarm/new; mv sys/nexus-alarm/new sys/nexus-alarm/ringing.json") }
  function alarms(l) { sh.go("echo '" + JSON.stringify(l) + "' > alarms") }

  // name, what to do, what must come true (or how long to wait), and whether to keep a picture
  readonly property var steps: [
    ["ready", () => { can("do alarm charge"); now = "agent" }, () => text("words").includes("Ready") && !at("setup") && Sys.canDo && Sys.agent === "claude", 1],
    ["order", () => order("turn on bluetooth"), () => agent.phase === "working" && agent.header === "AGENT // THINKING", 1],
    ["answer", null, () => text("answer") === "Bluetooth is on." && agent.input.text === "" && agent.header === "AGENT // READY", 1],
    ["one argument", null, () => called("nexus-do <turn on bluetooth>\n")],
    ["long answer", () => order("used my battery"), () => text("answer").includes("<b>"), 1],
    ["long answer over the keyboard", () => keys = true, 100, 1],
    ["short answer over the keyboard", () => order("turn on bluetooth"), () => text("answer") === "Bluetooth is on.", 1],
    ["question over the keyboard", () => order("restart the phone"), () => agent.phase === "ask", 1],
    ["error", () => { keys = false; order("bad") }, () => agent.phase === "error" && text("answer").includes("Atlantis"), 1],
    ["nonsense answer", () => order("broken"), () => agent.phase === "error" && text("answer") !== "Working on it..."],
    ["no answer", () => order("silent"), () => agent.phase === "error"],
    ["question", () => order("restart the phone"), () => agent.phase === "ask" && at("approve") !== null && text("question").includes("Restart"), 1],
    ["too early a tap", () => tap("approve"), () => agent.phase === "ask"],
    ["let the question settle", null, 600],
    ["no", () => tap("no"), () => text("answer") === "Not done." && !called("--approve")],
    ["question again", () => order("restart the phone"), () => agent.phase === "ask"],
    ["leaving is a no", () => now = "", () => agent.phase === "ready"],
    ["question once more", () => { now = "agent"; order("restart the phone") }, () => agent.phase === "ask"],
    ["settle", null, 600],
    ["approve", () => { tap("approve") }, () => text("answer") === "Carried out tok-1." && called("nexus-do <--approve> <tok-1>\n")],
    ["an order is no option", () => { order("--approve tok-2") }, () => called("nexus-do <approve tok-2>\n") && left === 1],
    ["to the AI agent", null, () => called("nexus-agent <approve tok-2>\n")],
    ["timeout", () => { now = "agent"; agent.patience = 700; order("slow") }, () => agent.phase === "working"],
    ["typing waits while it works", () => order("turn on bluetooth"), () => agent.input.text === "turn on bluetooth" && agent.order === "slow"],
    ["timed out", null, () => agent.phase === "error" && text("answer").includes("takes too long")],
    ["works after that", () => order("turn on bluetooth"), () => text("answer") === "Bluetooth is on."],

    ["listening", () => tap("ring"), () => Sys.listening && agent.header === "AGENT // LISTENING"],
    ["the ring moves", null, 400, 1],
    ["writing down", () => tap("ring"), () => Sys.voice === "transcribing" && agent.header === "AGENT // THINKING", 1],
    ["words come in two parts", () => type("turn on"), 300],
    ["second part", () => type(" bluetooth"), () => agent.counting, 1],
    ["sent by itself", null, () => text("answer") === "Bluetooth is on." && agent.input.text === "", 0, 4000],
    ["listening 2", () => tap("ring"), () => Sys.listening],
    ["writing down 2", () => tap("ring"), () => Sys.voice === "transcribing"],
    ["words 2", () => type("bad"), () => agent.counting],
    ["a touch stops it", () => { sh.go(": > calls"); tap("halt") }, () => !agent.counting && agent.input.text === "bad", 1],
    ["nothing is sent", null, 900],
    ["really not", null, () => agent.input.text === "bad" && !called("nexus-do")],
    ["typing by hand waits for Enter", () => type(" x"), 1000],
    ["still there", null, () => agent.input.text === "bad x" && !agent.counting && !called("nexus-do")],
    ["listening 3", () => { agent.input.text = ""; tap("ring") }, () => Sys.listening],
    ["said nothing", () => tap("ring"), () => text("words").includes("no words"), 0, 4000],
    ["typing after that", () => type("turn"), 1000],
    ["waits for Enter too", null, () => agent.input.text === "turn" && !called("nexus-do")],
    ["leave", () => { agent.input.text = ""; now = "" }, 100],

    ["a card goes to the agent", () => { now = "agent"; tap("[BRIEF]") }, () => called("nexus-agent <Give me a short brief") && now === ""],
    ["no agent", () => { Sys.agent = ""; now = "agent" }, () => at("setup") !== null, 1],
    ["its card leads to the set-up", () => tap("setup"), () => now === ""],
    ["no agent again", () => now = "agent", () => at("setup") !== null],
    ["simple orders work", () => order("turn on bluetooth"), () => text("answer") === "Bluetooth is on."],
    ["the rest needs setting up", () => { asked = 0; order("write a poem") }, () => asked === 1 && left === 4],
    ["nexus-do is gone", () => { can(""); Sys.agent = "claude"; sh.go(": > calls"); now = "agent" }, () => !Sys.canDo],
    ["straight to the agent", () => order("turn on bluetooth"), () => called("nexus-agent <turn on bluetooth>") && !called("nexus-do")],
    ["nexus-do vanished", () => { can("do"); sh.go("mv bin/nexus-do gone; : > calls"); now = "agent" }, 200],
    ["to the agent as well", () => order("turn on bluetooth"), () => called("nexus-agent <turn on bluetooth>")],

    ["an alarm rings, in a new folder", () => { now = ""; ring({ id: 1, kind: "alarm", name: "", at: 1798866000 }) }, () => Alarms.up && Alarms.lit && bell.item !== null, 1],
    ["a short touch", () => { const i = at("stop"); finger.mousePress(i, 82, 82, Qt.LeftButton, Qt.NoModifier, 0) }, 300],
    ["does not stop it", () => { finger.mouseRelease(at("stop"), 82, 82, Qt.LeftButton, Qt.NoModifier, 0) }, 900],
    ["it still rings", null, () => Alarms.up && !called("nexus-alarm")],
    ["a wandering touch", () => { const i = at("stop"); finger.mousePress(i, 82, 82, Qt.LeftButton, Qt.NoModifier, 0); finger.mouseMove(i, 82, -60, 0, Qt.LeftButton, Qt.NoModifier) }, 1000],
    ["neither", () => finger.mouseRelease(at("stop"), 82, -60, Qt.LeftButton, Qt.NoModifier, 0), () => Alarms.up && !called("nexus-alarm")],
    ["hold", () => finger.mousePress(at("stop"), 82, 82, Qt.LeftButton, Qt.NoModifier, 0), 450, 1],
    ["stopped", null, () => !Alarms.up && !Alarms.lit && called("nexus-alarm <stop>")],
    ["a long name", () => ring({ id: 2, kind: "reminder", name: "Take the blue folder and the passport photos to the town hall, second floor, and ask for the stamped copy of the form as well", at: 1798866000 }), () => Alarms.up, 1],
    ["lying down", () => turned = true, 200, 1],
    ["upright", () => turned = false, 200],
    ["a call comes first", () => Calls.calls = [{ id: "1", state: "incoming", name: "", number: "" }], () => !Alarms.up && Alarms.ringing !== null],
    ["then the alarm", () => Calls.calls = [], () => Alarms.up],
    ["snooze", () => tap("snooze"), () => !Alarms.up && called("nexus-alarm <snooze>")],
    ["a deaf program", () => { sh.go("touch deaf"); ring({ id: 3, kind: "timer", name: "", at: 1798866000 }) }, 100],
    ["rings 3", () => ring({ id: 3, kind: "timer", name: "", at: 1798866000 }), () => Alarms.up],
    ["says so", () => tap("snooze"), () => Alarms.failed, 1, 6000],
    ["can be hidden", () => tap("snooze"), () => !Alarms.up],
    ["the next one shows again", () => ring({ id: 4, kind: "alarm", name: "", at: 1798866060 }), () => Alarms.up],
    ["folder goes", () => sh.go("rm -r sys/nexus-alarm deaf"), () => !Alarms.up],
    ["folder comes back", () => ring({ id: 5, kind: "alarm", name: "", at: 1798866120 }), () => Alarms.up],
    ["over", () => sh.go("rm sys/nexus-alarm/ringing.json"), () => !Alarms.up],

    ["no alarms", () => now = "alarm", () => page.item.known, 1],
    ["add one", () => tap("add"), () => page.item.adding && page.item.note.startsWith("RINGS IN"), 1],
    ["days", () => { page.item.days = ["tue", "mon"]; at("nameField").text = "-- Early shift" }, () => at("save") !== null, 1],
    ["add over the keyboard", () => keys = true, 100, 1],
    ["saved", () => { keys = false; tap("save") }, () => called("nexus-alarm <add> <07:00> <--days> <mon,tue> <--name> <Early shift>\n") && !page.item.adding],
    ["five alarms", () => { now = ""; alarms([
      { id: 1, kind: "alarm", time: "07:00", days: ["mon", "tue", "wed", "thu", "fri"], date: null, name: "", on: true, next: 1798866000 },
      { id: 2, kind: "alarm", time: "06:15", days: ["mon", "wed", "sat"], date: null, name: "Early shift, take the big bag", on: false, next: null },
      { id: 3, kind: "alarm", time: "09:30", days: ["sat", "sun"], date: null, name: "", on: true, next: 1798866000 },
      { id: 4, kind: "timer", time: null, days: [], date: null, name: "Tea", on: true, next: 1798866000 },
      { id: 5, kind: "reminder", time: "18:00", days: [], date: "2027-01-05", name: "Call the dentist", on: true, next: 1799172000 }]) }, 200],
    ["listed", () => now = "alarm", () => page.item.list.length === 5, 1],
    ["switch on", () => tap("toggle"), () => called("nexus-alarm <on> <2>") && page.item.list[0].on],
    ["delete asks", () => tap("bin"), () => page.item.sure === "2" && !called("remove"), 1],
    ["deleted", () => tap("bin"), () => called("nexus-alarm <remove> <2>") && page.item.list.length === 4],
    ["refused", () => page.item.change(["add", "03:33"]), () => page.item.note === "NOT DONE // no more alarms fit"],

    ["no charging program", () => now = "battery", () => page.item.note.includes("NO ANSWER")],
    ["obeys", () => charge({}), () => text("sentence").includes("Waits at 80%") && !at("warning"), 1],
    ["limit", () => page.item.tell(["limit", 90]), () => page.item.s.limit === 90 && called("nexus-charge <limit> <90>")],
    ["smart off", () => tap("auto"), () => page.item.s.auto === false && called("nexus-charge <auto> <off>")],
    ["now", () => tap("now"), () => page.item.full && called("nexus-charge <now>\n"), 1],
    ["not now", () => tap("now"), () => !page.item.full && called("nexus-charge <now> <off>")],
    ["does not obey", () => charge({ obeys: false, percent: 93, why: "limit", text: "Should have stopped at 80%." }), () => at("warning") !== null, 1],
    ["not known", () => charge({ obeys: null, why: "limit", text: "Stops at 80%." }), () => page.item.s.obeys === null && !at("warning"), 1]
  ]
  property int asked: 0
  Connections { target: Sys; function onNeedAgent() { root.asked++ } }
  property int step: -1
  property double since: 0
  property int shots: 0
  function next() {
    step++; since = Date.now()
    if (step >= steps.length) { console.log("SCREENS DONE"); Qt.exit(0); return }
    if (steps[step][1]) steps[step][1]()
  }
  Timer {
    id: tick
    interval: 40; repeat: true; running: true
    onTriggered: {
      if (root.step < 0) return root.next()
      const s = root.steps[root.step], past = Date.now() - root.since
      const ok = typeof s[2] === "number" ? past >= s[2] : s[2]()
      if (!ok) { if (typeof s[2] !== "number" && past > (s[4] || 3000)) { console.log("FAILED: " + s[0] + " // " + agent.phase + " " + Sys.voice + " " + agent.say); Qt.exit(1) } return }
      console.log("STEP " + s[0])
      if (!s[3]) return root.next()
      tick.stop()
      wait.start()
    }
  }
  Timer { id: wait; interval: 60; onTriggered: stage.grabToImage(r => { r.saveToFile(Quickshell.env("SHOTS") + "/" + String(++root.shots).padStart(2, "0") + "-" + root.steps[root.step][0].replace(/[ ,]+/g, "-") + ".png"); root.next(); tick.start() }, Qt.size(stage.width * 2, stage.height * 2)) }
}
