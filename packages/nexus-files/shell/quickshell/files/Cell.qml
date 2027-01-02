import QtQuick
import QtQuick.Effects

// One card of the grid, as in the design. Pictures show themselves.
Item {
  id: root
  property var it
  property bool chosen
  property string facts
  readonly property string icon: /\.json$/i.test(it.name) && !it.dir ? "json" : ({ documents: "file", pictures: "image", projects: "edit", videos: it.dir ? "video" : "videos", work: "folder" })[it.kind] || it.kind
  signal tapped()
  signal held()
  Item {
    id: card
    anchors { fill: parent; margins: 7.5 }
    RectangularShadow { anchors.fill: parent; visible: root.chosen; radius: 10; blur: 16; spread: 1; color: "#70E0A04C" }
    Rectangle { anchors.fill: parent; radius: 10; color: root.chosen ? "#3a2f20" : m.pressed ? "#2e2f31" : "#232426"; border { width: 1; color: root.chosen ? Theme.amber : "#414244" } }
    Repeater { // the glow inside the frame
      model: root.chosen ? 9 : 0
      Rectangle { required property int index; anchors { fill: parent; margins: 1 + index * 1.5 } radius: 9 - index * 0.7; color: "transparent"; border { width: 1.5; color: Qt.rgba(0.88, 0.63, 0.3, 0.2 * Math.pow(1 - index / 9, 2)) } }
    }
    Corners { anchors { fill: parent; margins: -6 } visible: root.chosen; long: 21; round: 10 }
    Rectangle {
      visible: pic.status !== Image.Ready
      anchors.horizontalCenter: parent.horizontalCenter; y: 18; width: 51; height: 51; radius: 8; color: root.chosen ? "#5a4426" : "#372f25"; border { width: 1; color: root.chosen ? "#94703c" : "#64502f" }
      Ic { anchors.centerIn: parent; s: 28; name: root.icon; opacity: root.it.broken ? 0.4 : 1 }
    }
    Image { id: pic; x: 8; y: 8; width: parent.width - 16; height: 68; asynchronous: true; autoTransform: true; fillMode: Image.PreserveAspectCrop; sourceSize: Qt.size(256, 256); source: root.it.kind === "image" && root.it.size < 60e6 ? "file://" + root.it.path : "" }
    Txt { x: 8; y: 81; width: parent.width - 16; horizontalAlignment: Text.AlignHCenter; text: root.it.name; elide: Text.ElideMiddle; font { pixelSize: 15; weight: Font.DemiBold } }
    Txt { x: 8; y: 104; width: parent.width - 16; horizontalAlignment: Text.AlignHCenter; text: root.facts; color: root.chosen ? "#C9BFAE" : Theme.soft; font { family: Theme.sans; pixelSize: 13 } }
  }
  MouseArea { id: m; anchors.fill: parent; pressAndHoldInterval: 420; onClicked: root.tapped(); onPressAndHold: root.held() }
}
