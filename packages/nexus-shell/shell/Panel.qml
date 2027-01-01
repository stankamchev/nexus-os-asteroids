import QtQuick
import QtQuick.Shapes

// Hairline panel with 45 degree corners
Item {
  id: root
  property color fill: Theme.glass
  property color line: Theme.dim
  property real cut: 7
  default property alias content: inner.data
  Shape {
    anchors.fill: parent
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      strokeWidth: 1; strokeColor: root.line; fillColor: root.fill
      startX: root.cut; startY: 0.5
      PathLine { x: root.width - 0.5; y: 0.5 }
      PathLine { x: root.width - 0.5; y: root.height - root.cut }
      PathLine { x: root.width - root.cut; y: root.height - 0.5 }
      PathLine { x: 0.5; y: root.height - 0.5 }
      PathLine { x: 0.5; y: root.cut }
      PathLine { x: root.cut; y: 0.5 }
    }
  }
  Item { id: inner; anchors.fill: parent }
}
