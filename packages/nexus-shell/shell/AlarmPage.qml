import QtQuick
import Quickshell.Io

// The alarms nexus-alarm keeps: switch, delete, add
Item {
  id: root
  property var list: []
  property bool known: false
  property bool adding: false
  property string problem: ""
  property var hopes: ({})  // switches just tapped, until the program tells its list again
  property string sure: ""  // the one whose delete button was tapped once
  property var days: []
  readonly property var week: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
  readonly property string note: problem !== "" ? problem : adding ? "RINGS " + inTime(hours.value, minutes.value, days) : !known ? "" : next ? "NEXT // " + Alarms.when(next * 1000) : "NO ALARM IS ON"
  readonly property real next: list.filter(a => a.kind === "alarm" && a.on && a.next).map(a => a.next).sort((a, b) => a - b)[0] || 0
  function load() { if (lister.running) lister.again = true; else lister.running = true }
  function change(args) { if (changer.running) return false; problem = ""; changer.command = ["nexus-alarm"].concat(args.map(String)); changer.ok = false; changer.said = ""; changer.running = true; return true }
  function flip(a) { if (change([isOn(a) ? "off" : "on", a.id])) hopes = Object.assign({}, hopes, { [a.id]: !isOn(a) }) }
  function isOn(a) { return a.id in hopes ? hopes[a.id] : a.on }
  function remove(a) { if (sure !== String(a.id)) { sure = String(a.id); doubt.restart() } else { sure = ""; change(["remove", a.id]) } }
  function start() { problem = name.text = ""; days = []; adding = true; hours.start(7); minutes.start(0) }
  function save() {
    const t = [hours.value, minutes.value].map(x => String(x).padStart(2, "0")).join(":")
    const n = name.text.replace(/^[\s-]+/, "").trim() // a leading dash would be an option
    if (change(["add", t].concat(days.length ? ["--days", week.filter(d => days.includes(d)).join(",")] : [], n ? ["--name", n] : []))) changer.adds = true
  }
  function daysOf(a) {
    const d = a.days || []
    if (a.kind === "timer") return "TIMER"
    if (a.kind === "reminder") return "REMINDER" + (a.date ? " // " + a.date : "")
    if (d.length === 7) return "EVERY DAY"
    if (d.length === 5 && !d.includes("sat") && !d.includes("sun")) return "MON TO FRI"
    if (d.length === 2 && d.includes("sat") && d.includes("sun")) return "SAT AND SUN"
    return d.length ? week.filter(x => d.includes(x)).join(" ").toUpperCase() : a.date ? "ONCE // " + a.date : "ONCE"
  }
  function inTime(h, m, on) {
    if (!visible) return ""
    const now = new Date()
    for (let i = 0; i < 8; i++) {
      const t = new Date(now.getFullYear(), now.getMonth(), now.getDate() + i, h, m)
      if (t <= now || (on.length && !on.includes(week[(t.getDay() + 6) % 7]))) continue
      const min = Math.ceil((t - now) / 60000), d = Math.floor(min / 1440)
      return "IN " + (d ? d + (d > 1 ? " DAYS " : " DAY ") : "") + Math.floor(min / 60) % 24 + " H " + min % 60 + " MIN"
    }
    return ""
  }
  Component.onCompleted: load()
  Connections { target: Alarms; function onChanged() { root.load() } }
  Timer { id: doubt; interval: 3000; onTriggered: root.sure = "" }

  Process {
    id: lister
    property bool again: false
    command: ["nexus-alarm", "list", "--json"]
    stdout: StdioCollector {
      onStreamFinished: {
        let l = null; try { l = JSON.parse(text) } catch (e) {}
        if (!Array.isArray(l)) { root.problem = "NO ANSWER FROM THE ALARM PROGRAM"; return }
        root.list = l.sort((a, b) => (a.kind !== "alarm") - (b.kind !== "alarm") || (a.time || "").localeCompare(b.time || "")); root.hopes = ({}); root.known = true
      }
    }
    onRunningChanged: if (!running && again) { again = false; running = true }
  }
  Process {
    id: changer
    property bool adds: false
    property bool ok: false
    property string said: ""
    onExited: code => ok = code === 0
    stderr: SplitParser { onRead: l => { if (l.trim()) changer.said = l.trim() } }
    onRunningChanged: {
      if (running) return
      if (!ok) root.problem = "NOT DONE // " + (said || "THE ALARM PROGRAM DOES NOT ANSWER")
      else if (adds) { root.adding = false; Qt.inputMethod.hide() }
      adds = false; root.load()
    }
  }

  ListView {
    visible: !root.adding
    anchors { fill: parent; bottomMargin: 66 }
    clip: true; spacing: 8; model: root.list
    delegate: Rectangle {
      id: row
      required property var modelData
      readonly property bool on: root.isOn(modelData)
      readonly property bool asked: root.sure === String(modelData.id)
      readonly property bool alarm: modelData.kind === "alarm"
      width: ListView.view.width; height: modelData.name ? 100 : 84; radius: 6
      color: on ? "#59805A28" : "#40303030"
      border { width: 1; color: on ? Theme.amber : "#44907040" }
      Label { id: clockText; x: 16; y: 8; font.pixelSize: 34; opacity: row.on ? 1 : 0.6
        text: !row.alarm && row.modelData.next ? Qt.formatTime(new Date(row.modelData.next * 1000), "HH:mm") : row.modelData.time || "--:--" }
      Label { x: 16; y: 54; width: bin.x - 22; font.pixelSize: 12; color: row.on ? Theme.amber : Theme.text; opacity: row.on ? 1 : 0.7
        text: root.daysOf(row.modelData) }
      Label { visible: text !== ""; x: 16; y: 73; width: bin.x - 22; textFormat: Text.PlainText; text: row.modelData.name || ""; opacity: row.on ? 1 : 0.7 }
      Button { id: bin; objectName: "bin"; anchors { right: toggle.left; rightMargin: 8; verticalCenter: parent.verticalCenter } width: row.asked ? 84 : 48; height: 52; on: row.asked; size: row.asked ? 12 : 18; text: row.asked ? "DELETE?" : "\u2715"; onClicked: root.remove(row.modelData) }
      Button { id: toggle; objectName: "toggle"; visible: row.alarm; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } width: visible ? 64 : 0; height: 52; on: row.on; text: row.on ? "ON" : "OFF"; onClicked: root.flip(row.modelData) }
    }
  }
  Column {
    visible: root.known && !root.list.length && !root.adding
    width: parent.width; y: 60; spacing: 14
    Icon { anchors.horizontalCenter: parent.horizontalCenter; code: 0xF0020; font.pixelSize: 60; opacity: 0.6 }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "No alarms yet"; font.pixelSize: 16 }
  }
  Button { objectName: "add"; visible: !root.adding; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 54; size: 15; on: true; text: "ADD AN ALARM"; onClicked: root.start() }

  Flickable {
    id: form
    visible: root.adding
    anchors { fill: parent; bottomMargin: 66 }
    clip: true; contentHeight: fields.height; interactive: contentHeight > height; boundsBehavior: Flickable.StopAtBounds
    Column {
      id: fields
      width: parent.width; spacing: 14
      Frame {
        width: parent.width; height: 196
        Rectangle { x: 20; y: 68; width: parent.width - 40; height: 60; radius: 6; color: "#33D99B4E" }
        Row {
          anchors.centerIn: parent; spacing: 6
          Wheel { id: hours; count: 24 }
          Label { anchors.verticalCenter: parent.verticalCenter; text: ":"; font.pixelSize: 46; color: Theme.amber }
          Wheel { id: minutes; count: 60 }
        }
      }
      Row {
        width: parent.width; spacing: 5
        Repeater {
          model: root.week
          Button {
            required property string modelData
            width: (fields.width - 30) / 7; height: 50; size: 12; on: root.days.includes(modelData); text: modelData.toUpperCase()
            onClicked: root.days = on ? root.days.filter(d => d !== modelData) : root.days.concat([modelData])
          }
        }
      }
      Label { width: parent.width; font.pixelSize: 12; opacity: 0.75; text: root.days.length ? "Rings every week on the chosen days." : "No day chosen: it rings once." }
      Rectangle { width: parent.width; height: 48; radius: 4; color: "#59303030"; border { width: 1; color: Theme.dim }
        TextInput { id: name; objectName: "nameField"; anchors { fill: parent; leftMargin: 12; rightMargin: 12 } verticalAlignment: TextInput.AlignVCenter; clip: true; maximumLength: 60; color: Theme.text; font { family: Theme.mono; pixelSize: 15 } onAccepted: { focus = false }
          Label { anchors.verticalCenter: parent.verticalCenter; visible: name.text === ""; text: "name, if you like"; opacity: 0.6; font.pixelSize: 15 } }
      }
    }
  }
  Row {
    visible: root.adding
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom } spacing: 10
    Button { width: (parent.width - 10) / 2; height: 54; size: 15; text: "CANCEL"; onClicked: { root.adding = false; root.problem = "" } }
    Button { objectName: "save"; width: (parent.width - 10) / 2; height: 54; size: 15; on: true; text: "SAVE"; onClicked: root.save() }
  }
}
