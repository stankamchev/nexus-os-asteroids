import QtQuick
import QtQuick.Shapes

// HUD panel: hairline chamfered outline, bright corner brackets, top notch
Item {
  id: root
  property color fill: Theme.glass
  property real cut: 9
  property real arm: 20
  property bool notch: false
  property real backTop: -1 // set to draw the blurred wallpaper behind: where the window starts
  default property alias content: inner.data
  Loader { anchors.fill: parent; active: root.backTop >= 0; sourceComponent: Backdrop { screenY: root.backTop; cut: root.cut } }
  Shape {
    anchors.fill: parent
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      strokeWidth: 1; strokeColor: "#66907040"; fillColor: root.fill
      startX: root.cut; startY: 0.5
      PathLine { x: root.width - root.cut; y: 0.5 }
      PathLine { x: root.width - 0.5; y: root.cut }
      PathLine { x: root.width - 0.5; y: root.height - root.cut }
      PathLine { x: root.width - root.cut; y: root.height - 0.5 }
      PathLine { x: root.cut; y: root.height - 0.5 }
      PathLine { x: 0.5; y: root.height - root.cut }
      PathLine { x: 0.5; y: root.cut }
      PathLine { x: root.cut; y: 0.5 }
    }
    ShapePath {
      strokeWidth: 2; strokeColor: Theme.amber; fillColor: "transparent"; capStyle: ShapePath.FlatCap
      startX: 1; startY: root.arm
      PathLine { x: 1; y: root.cut }
      PathLine { x: root.cut; y: 1 }
      PathLine { x: root.arm; y: 1 }
      PathMove { x: root.width - root.arm; y: 1 }
      PathLine { x: root.width - root.cut; y: 1 }
      PathLine { x: root.width - 1; y: root.cut }
      PathLine { x: root.width - 1; y: root.arm }
      PathMove { x: root.width - 1; y: root.height - root.arm }
      PathLine { x: root.width - 1; y: root.height - root.cut }
      PathLine { x: root.width - root.cut; y: root.height - 1 }
      PathLine { x: root.width - root.arm; y: root.height - 1 }
      PathMove { x: root.arm; y: root.height - 1 }
      PathLine { x: root.cut; y: root.height - 1 }
      PathLine { x: 1; y: root.height - root.cut }
      PathLine { x: 1; y: root.height - root.arm }
    }
    ShapePath {
      strokeWidth: 1; strokeColor: root.notch ? Theme.dim : "transparent"; fillColor: root.notch ? "#66453A28" : "transparent"
      startX: root.width / 2 - 62; startY: 0.5
      PathLine { x: root.width / 2 - 55; y: 6 }
      PathLine { x: root.width / 2 + 55; y: 6 }
      PathLine { x: root.width / 2 + 62; y: 0.5 }
    }
  }
  Item { id: inner; anchors.fill: parent }
}
