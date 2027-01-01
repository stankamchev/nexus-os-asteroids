import QtQuick

// One line of the list, as in the design: number, icon, name, dots, what is inside.
Item {
  id: root
  property var it
  property int number
  property bool chosen
  property string facts
  signal tapped()
  signal held()
  height: 60
  Rectangle { anchors.fill: parent; radius: root.chosen ? 6 : 0; color: root.chosen ? Theme.chosen : m.pressed ? "#242526" : "transparent" }
  Rectangle { visible: !root.chosen; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
  Corners { anchors.fill: parent; visible: root.chosen }
  Txt { x: 6; width: 30; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: String(root.number).padStart(2, "0"); font.pixelSize: text.length > 3 ? 10 : 12; color: Theme.faint }
  Ic { x: 41; anchors.verticalCenter: parent.verticalCenter; name: root.it.kind; opacity: root.it.broken ? 0.4 : 1 }
  Txt { x: 74; y: 12; width: parent.width - 86; text: root.it.name; elide: Text.ElideMiddle; font { pixelSize: 15; weight: Font.DemiBold } }
  Item {
    x: 74; y: 32; width: parent.width - 86; height: 18
    Txt { id: f; anchors.right: parent.right; width: Math.min(implicitWidth, parent.width); text: root.facts; font.pixelSize: 12; color: root.chosen ? Theme.amber : Theme.soft }
    Item { clip: true; width: Math.max(0, parent.width - f.width - 8); height: parent.height; Text { text: ".".repeat(60); color: Theme.faint; font { family: Theme.mono; pixelSize: 12; letterSpacing: -0.4 } } }
  }
  MouseArea { id: m; anchors.fill: parent; pressAndHoldInterval: 420; onClicked: root.tapped(); onPressAndHold: root.held() }
}
