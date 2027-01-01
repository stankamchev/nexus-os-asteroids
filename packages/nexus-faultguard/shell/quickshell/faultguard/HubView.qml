import QtQuick
import Quickshell

Item {
  id: root
  property bool live: false
  property alias confirm: auto.sure
  signal openCase(int n)
  signal ask(int n)
  readonly property var s: Link.snap
  readonly property var c: s ? s.newest : null
  property var full: null  // the newest case with its question
  onCChanged: if (!c) full = null; else Link.ask("get_case", { case: c.case }, r => { if (r) root.full = r })
  property real now: Date.now() / 1000
  Timer { interval: 15000; repeat: true; triggeredOnStart: true; running: root.live; onTriggered: root.now = Date.now() / 1000 }
  function ago(t) { const d = Math.max(0, now - t); return d < 60 ? "now" : d < 3600 ? Math.floor(d / 60) + "m" : d < 86400 ? Math.floor(d / 3600) + "h" : Math.floor(d / 86400) + "d" }
  readonly property var names: ({ KERNEL: "KERNEL/MOD", SYSTEMD: "SYSTEMD", COREDUMPS: "COREDUMPS", HYPR: "HYPR / LUA", PACKAGES: "PACMAN ABI" })

  Flickable {
    anchors.fill: parent
    contentHeight: all.height; clip: true; boundsBehavior: Flickable.StopAtBounds
    Column {
      id: all
      width: parent.width; spacing: 7
      Panel {
        width: parent.width; height: 226; title: "OS INTEGRITY & FEEDBACK LOOP"
        Ring { x: 6; y: 34; width: 206; height: 184; solved: root.s ? root.s.solved : 0; total: root.s ? root.s.total : 0; open: root.s ? root.s.open : 0 }
        Head { x: 222; y: 34; text: "OS LAYER MATRIX"; font.pixelSize: 11; color: Theme.mist }
        Column {
          x: 222; y: 52; width: parent.width - 232; spacing: 5
          Repeater {
            model: ["KERNEL", "SYSTEMD", "COREDUMPS", "HYPR", "PACKAGES"]
            Rectangle {
              required property string modelData
              readonly property var v: root.s ? root.s.layers[modelData] : { open: 0, crit: 0 }
              width: parent.width; height: 29; radius: 2; color: v.open ? "#503a1c18" : "#402B3E42"; border.width: 1; border.color: v.open ? Theme.alarm : "#80506a6c"
              Head { x: 8; anchors.verticalCenter: parent.verticalCenter; text: root.names[parent.modelData]; font.pixelSize: 12 }
              Head { anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } font.pixelSize: 12
                text: parent.v.open ? (parent.v.crit ? "[" + parent.v.crit + " CRIT]" : "[" + parent.v.open + " ERR]") : "[OK]"; color: parent.v.open ? Theme.alarm : Theme.mist }
            }
          }
        }
      }
      Panel {
        width: parent.width; height: 238; title: "LIVE CRASH & FAULT STREAM"
        Rectangle { // the newest thing that is still open
          x: 10; y: 35; width: parent.width - 20; height: 34; radius: 2
          color: root.c ? "#50D99B4E" : "#402B3E42"; border.width: 1; border.color: root.c ? Theme.amber : "#80506a6c"
          Head { x: 10; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 20; font.pixelSize: 13; text: root.c ? "(!)  " + root.c.title + (root.c.count > 1 ? "  \u00d7" + root.c.count : "") : "NO OPEN FAULTS" }
          MouseArea { anchors.fill: parent; enabled: root.c !== null; onClicked: root.openCase(root.c.case) }
        }
        Txt { visible: root.s !== null && root.s.stream.length === 0; x: 12; y: 84; width: parent.width - 24; wrapMode: Text.Wrap; elide: Text.ElideNone; color: Theme.mist; text: "When a program crashes or a service fails, it shows up here and you get a notification." }
        Column {
          x: 10; y: 76; width: parent.width - 20; spacing: 5
          Repeater {
            model: 4
            Rectangle {
              id: line
              required property int index
              readonly property var r: root.s ? root.s.stream[index] || null : null
              readonly property bool done: r !== null && r.status !== "OPEN"
              visible: r !== null; width: parent.width; height: 33; radius: 2; color: done ? "#402B3E42" : "#402a1c18"; border.width: 1; border.color: done ? "#60506a6c" : "#80C85A32"
              Rectangle { width: 3; height: parent.height; color: line.done ? Theme.mist : line.r && line.r.severity === "CRIT" ? Theme.alarm : Theme.amber }
              Head { x: 11; anchors.verticalCenter: parent.verticalCenter; text: !line.r ? "" : line.done ? (line.r.repair === "done" ? "[RSI ]" : "[DONE]") : line.r.severity === "CRIT" ? "[CRIT]" : "[ERR ]"; font.pixelSize: 12; color: line.done ? Theme.mist : line.r && line.r.severity === "CRIT" ? Theme.alarm : Theme.amber }
              Txt { x: 57; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 100; text: line.r ? line.r.title + (line.r.count > 1 ? " \u00d7" + line.r.count : "") : ""; color: line.done ? Theme.mist : Theme.gold }
              Txt { anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter } text: line.r ? root.ago(line.done ? line.r.done : line.r.last) : ""; font.pixelSize: 10; color: Theme.mist }
              MouseArea { anchors.fill: parent; onClicked: root.openCase(line.r.case) }
            }
          }
        }
      }
      Panel {
        width: parent.width; height: 206; title: "AI REPAIR (ASKS YOU FIRST)"
        Head {
          id: auto
          property bool sure: false
          readonly property bool on: root.s !== null && root.s.auto
          anchors { right: parent.right; rightMargin: 12 } y: 6; text: sure ? "[ TAP AGAIN: " + (on ? "OFF ]" : "ON ]") : "[ AUTO: " + (on ? "ON ]" : "OFF ]"); color: on || sure ? Theme.amber : Theme.mist
          MouseArea { anchors { fill: parent; margins: -12 } onClicked: if (auto.sure) { auto.sure = false; Link.ask("set_auto", { on: !auto.on }, () => { }) } else { auto.sure = true; unsure.restart() } }
          Timer { id: unsure; interval: 8000; onTriggered: auto.sure = false }
        }
        Rectangle {
          x: 10; y: 35; width: parent.width - 20; height: 106; radius: 2; color: "#ff0e1112"; border.width: 1; border.color: "#60506a6c"
          Head { x: 9; y: 6; text: "[ REPAIR ORDER // PRIVATE DATA REMOVED ]"; font.pixelSize: 11; color: Theme.amber }
          Column {
            x: 9; y: 25; width: parent.width - 18; spacing: 4
            Repeater {
              model: auto.sure ? (auto.on ? ["> Off: the AI waits until you ask."] : ["> On: the AI looks at new faults by itself,",
                "> at most 5 a day, and tells you what it found.", "> Each report goes to your AI account, without", "> private data. Nothing changes without your yes."]) : !root.full ? ["> Nothing is broken, so there is nothing to repair."] : [
                "> Fault: " + root.full.title + " (" + root.full.code + ")",
                "> Place: " + (root.full.frame || root.full.unit || root.full.layer.toLowerCase()),
                "> Evidence: case #" + String(root.full.case).padStart(3, "0") + ", " + root.full.text.length + " lines recorded, " + root.full.log.length + " of log",
                "> Task: find it, ask me, repair it, check it."]
              Txt { required property string modelData; width: parent.width; text: modelData }
            }
          }
        }
        Row {
          x: 10; y: 150; width: parent.width - 20; height: 46; spacing: 8; opacity: root.c ? 1 : 0.4; enabled: root.c !== null
          Slide { width: parent.width - 96; height: 46; label: ">>> FIX IT FOR ME (SLIDE)"; onSent: root.ask(root.c.case) }
          Key {
            id: copy
            property bool done: false
            width: 88; height: 46; label: done ? "COPIED" : "[ COPY ]"
            onTapped: { Link.ask("get_prompt", { case: root.c.case }, r => { if (r) { Quickshell.execDetached(["wl-copy", "--", r.prompt]); copy.done = true; back.restart() } }) }
            Timer { id: back; interval: 1500; onTriggered: copy.done = false }
          }
        }
      }
    }
  }
}
