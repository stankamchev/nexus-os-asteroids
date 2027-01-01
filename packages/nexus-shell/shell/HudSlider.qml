import QtQuick

Item {
  id: root
  property string label
  property int code
  property real value: 0
  readonly property real shown: Math.max(0, Math.min(1, value))
  signal moved(real to)
  implicitHeight: 62
  Icon { anchors { left: parent.left; verticalCenter: track.verticalCenter } code: root.code }
  Label { x: 34; text: root.label + " // " + Math.round(root.value * 100) + "%"; color: Theme.amber }
  Rectangle {
    id: track
    x: 34; y: 28; width: parent.width - 34; height: 6; radius: 3; color: "#66504840"
    Rectangle { width: parent.width * root.shown; height: 6; radius: 3; color: Theme.amber }
    Rectangle { x: parent.width * root.shown - 4; y: -5; width: 8; height: 16; radius: 2; color: "#F2B560" }
    Repeater { model: 17; Rectangle { required property int index; x: index * (track.width - 1) / 16; y: 14; width: 1; height: index % 4 ? 4 : 8; color: Theme.dim } }
  }
  MouseArea {
    anchors { fill: parent; leftMargin: 34 }
    preventStealing: true
    function at(x) { root.moved(Math.max(0, Math.min(1, x / width))) }
    onPressed: m => at(m.x)
    onPositionChanged: m => at(m.x)
  }
}
