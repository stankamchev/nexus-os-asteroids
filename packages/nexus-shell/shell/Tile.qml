import QtQuick

// Quick setting: tap to switch, hold for its page
Rectangle {
  id: root
  property int code
  property string text
  property string sub
  property bool on: false
  property bool more: false
  signal clicked()
  signal held()
  radius: 6
  color: area.pressed ? Theme.dim : on ? "#59805A28" : "#59303030"
  border { width: on ? 1.5 : 1; color: on ? Theme.amber : "#66907040" }
  Column {
    anchors { left: parent.left; right: parent.right; margins: 4; verticalCenter: parent.verticalCenter }
    spacing: 1
    Icon { anchors.horizontalCenter: parent.horizontalCenter; code: root.code; opacity: root.on ? 1 : 0.65 }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.text; font.pixelSize: 11 }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.sub; opacity: 0.65; font.pixelSize: 10 }
  }
  Icon { visible: root.more; anchors { right: parent.right; top: parent.top; margins: 4 } code: 0xF0142; font.pixelSize: 14; opacity: 0.8 }
  MouseArea { id: area; anchors.fill: parent; onClicked: root.clicked(); onPressAndHold: root.held() }
}
