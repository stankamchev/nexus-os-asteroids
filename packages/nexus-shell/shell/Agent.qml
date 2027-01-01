import QtQuick
import Quickshell
import Quickshell.Wayland

// Speak or type to the agent. The keyboard pushes this screen up.
PanelWindow {
  id: root
  property bool open: false
  property var notes: []
  visible: open; color: "transparent"
  anchors { top: true; bottom: true; left: true; right: true }
  exclusionMode: ExclusionMode.Normal
  WlrLayershell.namespace: "nexus-agent"
  WlrLayershell.layer: WlrLayer.Top
  WlrLayershell.keyboardFocus: open ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
  onOpenChanged: if (open) prompt.input.forceActiveFocus()
  function send(t) { if (Sys.listening) Sys.toggleVoice(); open = false; Sys.ask(t) }
  Image { anchors { top: parent.top; topMargin: -44; left: parent.left; right: parent.right } height: 897; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
  Rectangle { anchors.fill: parent; color: "#8C14100C" }
  Ring {
    readonly property real room: bottomPart.y - 70
    anchors.horizontalCenter: parent.horizontalCenter; y: 26
    width: Math.max(0, Math.min(330, room)); height: width; visible: room > 160
    wave: true; live: Sys.listening
    MouseArea { anchors.fill: parent; onClicked: Sys.toggleVoice() }
  }
  Column {
    id: bottomPart
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 11 }
    spacing: 22
    Label { x: 22; width: parent.width - 44; font.pixelSize: 16; wrapMode: Text.Wrap; maximumLineCount: 3
      text: Sys.listening ? "> listening. Tap the ring to stop." : prompt.input.text ? "> " + prompt.input.text : "> Ready. Awaiting directive." }
    Row {
      width: parent.width; spacing: 11
      Repeater {
        model: [["[BRIEF]", root.notes.length + " unread\nnotifications", "Give me a short brief of this phone: failed services, battery, storage and pending package updates. Only read, change nothing."],
                ["[SYS]", Sys.failed + " errors\n" + Sys.temp + "\u00b0C", "Check this phone's failed services and recent errors and explain them. Only read, change nothing."]]
        Frame {
          required property var modelData
          width: (parent.width - 11) / 2; height: 92
          fill: card.pressed ? Theme.dim : Theme.glass
          Label { x: 17; y: 15; text: modelData[0]; font.pixelSize: 14; color: Theme.amber }
          Label { x: 17; y: 38; text: modelData[1]; font.pixelSize: 14 }
          MouseArea { id: card; anchors.fill: parent; onClicked: root.send(modelData[2]) }
        }
      }
    }
    Prompt { id: prompt; width: parent.width; height: 46; onSubmitted: t => root.send(t); onVoice: { input.forceActiveFocus(); Sys.toggleVoice() } onTerminal: root.send("") }
  }
}
