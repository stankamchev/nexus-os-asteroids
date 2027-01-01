import QtQuick

// A button: amber when it is the main thing to do.
Panel {
  id: root
  property string label
  property bool primary: false
  property bool on: true
  signal tapped()
  cut: 7
  lit: on
  opacity: on ? 1 : 0.45
  fill: press.pressed ? "#806b4a22" : primary ? Theme.amber : "#f01c2224"
  Head { anchors.centerIn: parent; width: Math.min(implicitWidth, parent.width - 10); text: root.label; color: root.primary ? "#1a1408" : Theme.amber; font.pixelSize: 13 }
  MouseArea { id: press; anchors.fill: parent; enabled: root.on; onClicked: root.tapped() }
}
