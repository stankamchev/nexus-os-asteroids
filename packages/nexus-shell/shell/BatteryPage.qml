import QtQuick
import Quickshell.Io

// Charging, as nexus-charge tells it
Item {
  id: root
  property string problem: ""
  readonly property var s: file.value
  readonly property bool full: s !== null && s.why === "now"
  readonly property string note: problem !== "" ? problem : !s ? "NO ANSWER FROM THE CHARGING PROGRAM" : s.plugged ? "PLUGGED IN" : "ON BATTERY"
  function tell(args) { if (teller.running) return; problem = ""; teller.command = ["nexus-charge"].concat(args.map(String)); teller.ok = false; teller.said = ""; teller.running = true }
  StateFile { id: file; folder: "nexus-charge"; name: "state.json" }
  Process {
    id: teller
    property bool ok: false
    property string said: ""
    onExited: code => ok = code === 0
    stderr: SplitParser { onRead: l => { if (l.trim()) teller.said = l.trim() } }
    onRunningChanged: if (!running && !ok) root.problem = "NOT DONE // " + (said || "THE CHARGING PROGRAM DOES NOT ANSWER")
  }
  Flickable {
    anchors.fill: parent; clip: true; contentHeight: all.height; interactive: contentHeight > height; boundsBehavior: Flickable.StopAtBounds
    Column {
      id: all
      width: parent.width; spacing: 16
      Frame {
        width: parent.width; height: Math.max(104, words.height + 36)
        Label { id: big; x: 20; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 46; color: Theme.amber; text: (Sys.battery || (root.s ? root.s.percent : 0)) + "%" }
        Label { id: words; objectName: "sentence"; anchors { left: big.right; leftMargin: 20; right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } font.pixelSize: 15; wrapMode: Text.Wrap; maximumLineCount: 6; textFormat: Text.PlainText; text: root.s ? root.s.text || "" : "Nothing is known about charging right now." }
      }
      Rectangle {
        objectName: "warning"
        visible: root.s !== null && root.s.obeys === false
        width: parent.width; height: warning.height + 26; radius: 6; color: "#33E0603A"; border { width: 1.5; color: Theme.warn }
        Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; code: 0xF0026; color: Theme.warn }
        Label { id: warning; x: 50; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 64; wrapMode: Text.Wrap; font.pixelSize: 14
          text: "The charger does not obey. The battery charges past the limit, so these settings do nothing now." }
      }
      Label { visible: root.s !== null && root.s.obeys === null; width: parent.width; wrapMode: Text.Wrap; opacity: 0.75; text: "Not checked yet whether the charger obeys. That shows when the battery reaches the limit." }
      Column {
        width: parent.width; spacing: 16; visible: root.s !== null
        Label { color: Theme.amber; text: "STOP CHARGING AT" }
        Row {
          width: parent.width; spacing: 6
          Repeater {
            model: [80, 85, 90, 95, 100]
            Button { required property int modelData; width: (all.width - 24) / 5; height: 52; size: 15; on: root.s !== null && root.s.limit === modelData; text: modelData + "%"; onClicked: root.tell(["limit", modelData]) }
          }
        }
        Item {
          width: parent.width; height: Math.max(52, smart.height)
          Column {
            id: smart
            anchors.verticalCenter: parent.verticalCenter; width: parent.width - 100; spacing: 4
            Label { text: "SMART CHARGING"; color: Theme.amber }
            Label { width: parent.width; wrapMode: Text.Wrap; font.pixelSize: 12; opacity: 0.75; text: "Waits at the limit overnight and is full shortly before you get up." }
          }
          Button { objectName: "auto"; anchors { right: parent.right; verticalCenter: parent.verticalCenter } width: 84; height: 52; on: root.s !== null && root.s.auto === true; text: on ? "ON" : "OFF"; onClicked: root.tell(["auto", on ? "off" : "on"]) }
        }
        Button { objectName: "now"; width: parent.width; height: 58; size: 15; on: root.full; text: root.full ? "STOP CHARGING TO 100%" : "CHARGE TO 100% NOW"; sub: root.full ? "GOES BACK TO " + root.s.limit + "%" : "ONCE, THEN THE LIMIT IS BACK"; onClicked: root.tell(root.full ? ["now", "off"] : ["now"]) }
      }
    }
  }
}
