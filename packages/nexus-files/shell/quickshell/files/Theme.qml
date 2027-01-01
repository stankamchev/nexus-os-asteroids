pragma Singleton
import Quickshell
import QtQuick

Singleton {
  readonly property color amber: "#E0A04C"
  readonly property color base: "#1a1b1d"
  readonly property color raised: "#323335"
  readonly property color sheet: "#242527"
  readonly property color line: "#3a3a3a"
  readonly property color text: "#F4F2EE"
  readonly property color soft: "#A5A29C"
  readonly property color faint: "#85827C"
  readonly property color warn: "#E8775A"
  readonly property color chosen: "#33291c"
  readonly property string mono: "JetBrainsMono Nerd Font"
  readonly property string sans: "Adwaita Sans"
  function size(n) {
    if (n < 0) return ""
    if (n < 1000) return n + " B"
    for (const u of ["KB", "MB", "GB", "TB"]) { n /= 1000; if (n < 999.5 || u === "TB") return (n < 10 ? n.toFixed(1) : n < 100 && u !== "KB" && u !== "MB" ? n.toFixed(1) : Math.round(n)) + " " + u }
  }
  function items(n) { return n === 1 ? "1 item" : n + " items" }
  function when(t) { return Qt.formatDateTime(new Date(t * 1000), "d MMM yyyy, HH:mm") }
}
