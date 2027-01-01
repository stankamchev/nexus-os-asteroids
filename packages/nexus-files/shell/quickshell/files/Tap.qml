import QtQuick

// An icon that can be pressed; the finger gets more room than the eye sees.
Item {
  id: root
  property string icon
  property string tone: "-w"
  property string label
  property bool on: true
  property int s: 21
  signal tapped()
  width: 46; height: 46; opacity: on ? 1 : 0.35
  Rectangle { anchors.fill: parent; anchors.margins: 2; radius: 10; color: "#ffffff"; opacity: m.pressed ? 0.1 : 0 }
  Ic { name: root.icon; tone: root.tone; s: root.s; anchors.horizontalCenter: parent.horizontalCenter; y: root.label ? 7 : (parent.height - height) / 2 }
  Txt { visible: root.label !== ""; text: root.label; font { family: Theme.sans; pixelSize: 11 } color: root.tone === "" ? Theme.amber : Theme.text; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 4 } }
  MouseArea { id: m; anchors.fill: parent; enabled: root.on; onClicked: root.tapped() }
}
