pragma Singleton
import QtQuick
import Quickshell

Singleton {
  readonly property color amber: "#D99B4E"
  readonly property color gold: "#F0D5A0"
  readonly property color teal: "#2B3E42"
  readonly property color mist: "#7F9A9C" // teal that can still be read on charcoal
  readonly property color charcoal: "#161718"
  readonly property color glass: "#e0161718"
  readonly property color line: "#5a7a6d55"
  readonly property color alarm: "#E0694A"
  readonly property string head: share.status === FontLoader.Ready ? share.name : "monospace"
  readonly property string mono: "JetBrainsMono Nerd Font"
  FontLoader { id: share; source: Qt.resolvedUrl("fonts/ShareTechMono-Regular.ttf") }
  function heat(x) { // 0 calm slate .. 1 glowing amber
    const t = Math.max(0, Math.min(1, x))
    return Qt.rgba(0.17 + 0.68 * t, 0.243 + 0.365 * t, 0.259 + 0.047 * t, 1)
  }
}
