import QtQuick
import Quickshell
import Quickshell.Wayland

// Full-screen sheet that closes when its empty area is tapped
PanelWindow {
  id: root
  property bool open: false
  property string name
  default property alias content: body.data
  visible: open
  color: "transparent"
  anchors { top: true; bottom: true; left: true; right: true }
  exclusionMode: ExclusionMode.Ignore
  WlrLayershell.namespace: "nexus-" + name
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
  Rectangle { anchors.fill: parent; color: "#A6100E0C" }
  MouseArea { anchors.fill: parent; onClicked: root.open = false }
  Item { id: body; anchors.fill: parent }
}
