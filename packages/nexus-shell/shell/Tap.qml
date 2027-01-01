import QtQuick

// Rounded icon button
Rectangle {
  id: root
  property int code
  property int size: 24
  property real backTop: -1 // as in Frame
  signal clicked()
  width: 52; height: 52; radius: 8
  color: "transparent"
  Loader { anchors.fill: parent; active: root.backTop >= 0; sourceComponent: Backdrop { screenY: root.backTop; cut: root.radius; round: true } }
  Rectangle { id: face; anchors.fill: parent; radius: root.radius; color: area.pressed ? Theme.dim : "#B31C1E1F"; border { width: 1; color: "#80907040" } }
  Icon { anchors.centerIn: parent; code: root.code; font.pixelSize: root.size }
  MouseArea { id: area; anchors.fill: parent; onClicked: root.clicked() }
}
