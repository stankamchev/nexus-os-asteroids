import QtQuick

// Nothing leaves the phone until the block has been dragged all the way across.
Panel {
  id: root
  property bool busy: false
  property string label: ">>> ASK THE AI MODEL (SLIDE)"
  signal sent()
  cut: 7; lit: true; fill: "#ff14181a"
  Rectangle { x: 4; y: 4; height: parent.height - 8; width: knob.x + knob.width - 4; color: "#50D99B4E" }
  Head { anchors.centerIn: parent; anchors.horizontalCenterOffset: 22; text: root.busy ? "SENDING..." : root.label; color: Theme.amber; opacity: root.busy ? 1 : 1 - knob.x / (root.width * 0.8) }
  Rectangle {
    id: knob
    x: 4; y: 4; width: 52; height: parent.height - 8; radius: 2; color: Theme.amber
    Row { anchors.centerIn: parent; spacing: 5; Repeater { model: 3; Rectangle { width: 2; height: 16; color: "#802a1c08" } } }
    Behavior on x { enabled: !grab.drag.active; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    MouseArea {
      id: grab
      anchors { fill: parent; margins: -4 }
      enabled: !root.busy; preventStealing: true
      drag { target: knob; axis: Drag.XAxis; minimumX: 4; maximumX: root.width - knob.width - 4; threshold: 2 }
      onReleased: { const all = knob.x >= root.width - knob.width - 12; knob.x = 4; if (all) root.sent() }
      onCanceled: knob.x = 4
    }
  }
}
