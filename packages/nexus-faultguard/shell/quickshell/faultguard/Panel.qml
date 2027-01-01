import QtQuick
import QtQuick.Shapes

// Smoked glass plate with cut corners and an optional title strip.
Item {
  id: root
  property string title
  property real cut: 9
  property color fill: Theme.glass
  property color edge: Theme.line
  property bool lit: false
  Shape {
    anchors.fill: parent
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      fillColor: root.fill; strokeColor: root.lit ? Theme.amber : root.edge; strokeWidth: 1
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
  }
  Rectangle { visible: root.title !== ""; x: 1; y: 26; width: parent.width - 2; height: 1; color: root.edge }
  Head { visible: root.title !== ""; x: 12; y: 6; width: parent.width - 24; text: root.title }
}
