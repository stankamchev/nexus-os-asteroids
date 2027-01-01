import QtQuick

// Who started it, what broke, and where inside.
Item {
  id: root
  property var c: null
  readonly property var nodes: {
    if (!c) return []
    const place = c.frame ? c.frame.split(" in ").pop() : c.layer === "SYSTEMD" ? (c.result || "failed") : c.code
    const from = c.android ? "WAYDROID" : c.unit ? c.unit.replace(/\.(service|scope)$/, "") : c.layer === "KERNEL" ? "kernel" : "system"
    return [["FROM", from], [c.layer === "PACKAGES" ? "PACKAGE" : "BROKE", c.name], ["PLACE", place]]
  }
  Row {
    anchors.centerIn: parent; spacing: 0
    Repeater {
      model: root.nodes
      Row {
        id: node
        required property int index
        required property var modelData
        readonly property bool hit: index === 1
        Item { visible: node.index > 0; width: 20; height: 50
          Rectangle { y: 25; width: 15; height: 1; color: Theme.amber }
          Txt { x: 11; y: 17; text: "\u25b8"; color: Theme.amber } }
        Rectangle {
          width: (root.width - 40) / 3; height: 50; radius: 2; color: node.hit ? "#503a1c18" : "#402B3E42"; border.width: 1; border.color: node.hit ? Theme.alarm : "#80506a6c"
          Repeater { // crosshair
            model: node.hit ? 4 : 0
            Rectangle { required property int index; x: index < 2 ? (index ? parent.width - 4 : -5) : parent.width / 2; y: index < 2 ? parent.height / 2 : (index === 2 ? -5 : parent.height - 4); width: index < 2 ? 9 : 1; height: index < 2 ? 1 : 9; color: Theme.alarm }
          }
          Head { x: 7; y: 6; text: node.modelData[0]; font.pixelSize: 10; color: node.hit ? Theme.alarm : Theme.mist }
          Txt { x: 7; y: 24; width: parent.width - 12; text: node.modelData[1]; elide: Text.ElideMiddle }
        }
      }
    }
  }
}
