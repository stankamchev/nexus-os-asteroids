import QtQuick

// Row that can be thrown away sideways
Item {
  id: root
  signal gone()
  default property alias content: body.data
  Item {
    id: body
    width: parent.width; height: parent.height
    opacity: 1 - Math.min(0.8, Math.abs(x) / root.width)
    Behavior on x { enabled: !drag.active; NumberAnimation { duration: 140 } }
  }
  DragHandler {
    id: drag
    target: body; yAxis.enabled: false
    grabPermissions: PointerHandler.CanTakeOverFromAnything
    onActiveChanged: if (!active) { if (Math.abs(body.x) > root.width * 0.3) root.gone(); body.x = 0 }
  }
}
