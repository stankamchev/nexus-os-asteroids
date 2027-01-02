import QtQuick
import Quickshell
import Quickshell.Wayland

// Speak or type to the agent. The keyboard pushes this screen up.
PanelWindow {
  id: root
  property bool open: false
  property alias notes: view.notes
  readonly property string header: view.header
  visible: open; color: "transparent"
  anchors { top: true; bottom: true; left: true; right: true }
  exclusionMode: ExclusionMode.Normal
  WlrLayershell.namespace: "nexus-agent"
  WlrLayershell.layer: WlrLayer.Top
  WlrLayershell.keyboardFocus: open ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
  AgentView { id: view; anchors.fill: parent; live: root.open; onLeave: root.open = false }
}
