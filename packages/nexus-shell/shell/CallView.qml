import QtQuick

// Incoming and running call. Used over apps and inside the lock screen.
Item {
  id: root
  readonly property var call: Calls.shown
  readonly property bool incoming: call !== null && call.state === "incoming"
  property bool keys: false
  property string typed: ""
  onCallChanged: if (!call) { keys = false; typed = "" }
  Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
  Rectangle { anchors.fill: parent; color: "#A6100C0A" }
  MouseArea { anchors.fill: parent }
  component Round: Column {
    id: r
    property int code
    property string text
    property color tint: Theme.amber
    property bool on: false
    property int size: 70
    signal clicked()
    spacing: 8
    Rectangle {
      anchors.horizontalCenter: parent.horizontalCenter
      width: r.size; height: r.size; radius: r.size / 2
      color: a.pressed || r.on ? Qt.alpha(r.tint, 0.35) : "#B3161718"; border { width: 2; color: r.tint }
      Icon { anchors.centerIn: parent; code: r.code; color: r.tint; font.pixelSize: r.size * 0.42 }
      MouseArea { id: a; anchors.fill: parent; onClicked: r.clicked() }
    }
    Label { anchors.horizontalCenter: parent.horizontalCenter; text: r.text; font.pixelSize: 12 }
  }
  Label { x: 24; y: 16; text: root.incoming ? "COMMS // INCOMING" : "COMMS // " + (root.call ? root.call.state.toUpperCase() : ""); font.pixelSize: 12; color: Theme.amber }
  Button {
    visible: !root.incoming; width: 84; height: 32; text: "HIDE"; size: 12
    anchors { right: parent.right; rightMargin: 20 } y: 44
    onClicked: Calls.hidden = true
  }
  Button {
    visible: !root.incoming && Alarms.ringing !== null; width: 190; height: 44; text: "ALARM IS RINGING"; on: true
    x: 20; y: 38
    onClicked: Calls.hidden = true // the alarm is behind
  }
  Ring {
    anchors.horizontalCenter: parent.horizontalCenter; y: 84; width: 230; height: 230
    wave: true; live: root.visible && Sys.screenOn && (root.incoming || (root.call !== null && root.call.state === "active"))
    Icon { anchors.centerIn: parent; code: 0xF0004; font.pixelSize: 54 }
  }
  Column {
    y: 334; width: parent.width - 40; x: 20; spacing: 6
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Calls.title(root.call); font.pixelSize: 27; textFormat: Text.PlainText }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; visible: root.call !== null && root.call.name !== ""; text: root.call ? root.call.number : ""; opacity: 0.7; textFormat: Text.PlainText }
    Label {
      width: parent.width; horizontalAlignment: Text.AlignHCenter; color: Theme.amber; font.pixelSize: 16
      text: !root.call ? "" : root.incoming ? "is calling" : root.call.state === "active" ? Calls.time(root.call) : root.call.state === "held" ? "on hold" : root.call.state + "..."
    }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; visible: root.incoming && Calls.current !== null; font.pixelSize: 12; color: Theme.warn; text: "answering puts the other call on hold or ends it" }
  }
  Grid {
    visible: root.keys && !root.incoming
    anchors { horizontalCenter: parent.horizontalCenter; bottom: controls.top; bottomMargin: 12 }
    columns: 3; spacing: 7
    Repeater {
      model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"]
      Button { required property string modelData; width: 86; height: 42; text: modelData; size: 20; onClicked: { if (root.call) { root.typed += modelData; Calls.send("dtmf " + root.call.id + " " + modelData) } } }
    }
  }
  Row {
    visible: root.incoming
    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 90 }
    spacing: 110
    Round { size: 84; code: 0xF03F5; text: "DECLINE"; tint: Theme.warn; onClicked: if (root.call) Calls.send("hangup " + root.call.id) }
    Round { size: 84; code: 0xF03F2; text: "ANSWER"; tint: "#8FB573"; onClicked: if (root.call) Calls.send("accept " + root.call.id) }
  }
  Column {
    id: controls
    visible: !root.incoming
    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 44 }
    spacing: 22
    Row {
      anchors.horizontalCenter: parent.horizontalCenter; spacing: 34
      Round { code: 0xF036D; text: Calls.muted ? "MUTED" : "MUTE"; on: Calls.muted; onClicked: Calls.send("mute " + (Calls.muted ? "off" : "on")) }
      Round { code: 0xF061C; text: "KEYPAD"; on: root.keys; onClicked: root.keys = !root.keys }
      Round { code: 0xF04C3; text: "SPEAKER"; on: Calls.speaker; onClicked: Calls.send("speaker " + (Calls.speaker ? "off" : "on")) }
    }
    Round { anchors.horizontalCenter: parent.horizontalCenter; size: 80; code: 0xF03F5; text: "END"; tint: Theme.warn; onClicked: if (root.call) Calls.send("hangup " + root.call.id) }
  }
  // At the ear: black and deaf to touch
  Rectangle { anchors.fill: parent; color: "black"; visible: Calls.near && !Calls.speaker; MouseArea { anchors.fill: parent } }
}
