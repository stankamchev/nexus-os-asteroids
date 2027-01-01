import QtQuick
import Quickshell
import Quickshell.Widgets

Item {
  id: root
  property var app
  onVisibleChanged: if (visible && box.picture === "") box.look++
  property bool label: true
  signal chosen()
  height: label ? 94 : 62
  Panel {
    id: box
    width: 58; height: 58; anchors.horizontalCenter: parent.horizontalCenter
    fill: area.pressed ? Theme.dim : Theme.glass
    property int look: 0 // a new app is listed before its picture is there: look again when shown
    readonly property string picture: look >= 0 ? Quickshell.iconPath(root.app.icon, true) : ""
    IconImage { visible: box.picture !== ""; anchors.centerIn: parent; implicitSize: 36; source: box.picture }
    // No picture in the icon theme: the app's first letter
    Label { visible: box.picture === ""; anchors.centerIn: parent; text: root.app.name.charAt(0).toUpperCase(); font.pixelSize: 28; color: Theme.amber }
  }
  Label { visible: root.label; anchors { top: box.bottom; topMargin: 4 } width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.app.name; font.pixelSize: 10 }
  MouseArea { id: area; anchors.fill: parent; onClicked: root.chosen() }
}
