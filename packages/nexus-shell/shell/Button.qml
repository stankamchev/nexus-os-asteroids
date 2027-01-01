import QtQuick

Panel {
  id: root
  property string text
  property string sub
  property bool on: false
  property int size: 13
  signal clicked()
  signal held()
  line: on ? Theme.amber : Theme.dim
  fill: area.pressed ? Theme.dim : (on ? "#33D99B4E" : Theme.glass)
  Column {
    anchors.centerIn: parent
    width: parent.width - 12
    spacing: 2
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.text; font.pixelSize: root.size; color: root.on ? Theme.amber : Theme.text }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; visible: root.sub !== ""; text: root.sub; font.pixelSize: 10; opacity: 0.7 }
  }
  MouseArea { id: area; anchors.fill: parent; onClicked: root.clicked(); onPressAndHold: root.held() }
}
