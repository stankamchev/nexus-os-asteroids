import QtQuick

// A new notification. Tap: open it. Flick up: put it away for later. Sideways: throw it out.
Item {
  id: root
  property var n: null
  property int more: 0
  property bool closed: false // on the lock screen it tells only who, not what
  readonly property var keys: n && !closed ? [...n.actions].filter(a => a.identifier !== "default" && a.text).slice(0, 3) : []
  readonly property bool loud: n !== null && n.urgency === 2
  signal tapped()
  signal hidden()
  signal gone()
  signal chosen(var action)
  height: box.height
  onNChanged: { box.x = box.y = 0; if (n) drop.restart() }
  NumberAnimation { id: drop; target: box; property: "y"; from: -60; to: 0; duration: 180; easing.type: Easing.OutCubic }
  MouseArea {
    id: area
    property real x0
    property real y0
    anchors.fill: parent; preventStealing: true
    onPressed: m => { x0 = m.x; y0 = m.y }
    onPositionChanged: m => { const dx = m.x - x0, dy = m.y - y0; if (Math.abs(dx) > Math.abs(dy)) { box.x = dx; box.y = 0 } else { box.x = 0; box.y = Math.min(0, dy) } }
    onReleased: m => {
      const dx = m.x - x0, dy = m.y - y0
      if (Math.abs(dx) > root.width * 0.3 && !root.closed) root.gone()
      else if (dy < -24) root.hidden()
      else if (Math.abs(dx) < 10 && Math.abs(dy) < 10) root.tapped()
      box.x = box.y = 0
    }
    onCanceled: box.x = box.y = 0
  }
  Frame {
    id: box
    width: parent.width; height: col.height + 24; arm: 16
    fill: area.pressed ? Theme.teal : Theme.sheet
    opacity: 1 - Math.min(0.8, Math.abs(x) / width)
    Rectangle { x: 14; y: 18; width: 8; height: 8; radius: 4; color: root.loud ? Theme.warn : Theme.amber }
    Column {
      id: col
      x: 32; y: 12; width: parent.width - 46; spacing: 4
      Item {
        width: parent.width; height: 18
        Label { width: parent.width - 70; color: root.loud ? Theme.warn : Theme.amber; font.pixelSize: 12; textFormat: Text.PlainText; text: root.n ? (root.n.appName || "SYSTEM").toUpperCase() : "" }
        Label { anchors.right: parent.right; font.pixelSize: 11; opacity: 0.7; text: root.more ? "+" + root.more + " MORE" : "NOW" }
      }
      Label { width: parent.width; font { pixelSize: 15; bold: true } wrapMode: Text.Wrap; maximumLineCount: 2; textFormat: Text.PlainText; text: !root.n ? "" : root.closed ? "New notification" : root.n.summary }
      Label { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 3; textFormat: Text.PlainText; opacity: 0.85; text: root.n && !root.closed ? root.n.body : "" }
      Row {
        visible: root.keys.length > 0; spacing: 8; topPadding: 4
        Repeater { model: root.keys; Button { required property var modelData; width: (col.width - 8 * (root.keys.length - 1)) / root.keys.length; height: 36; text: modelData.text; onClicked: root.chosen(modelData) } }
      }
    }
  }
}
