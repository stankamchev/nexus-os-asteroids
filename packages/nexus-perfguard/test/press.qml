// Presses UNDO THE REPAIR like a finger, and waits until the button says that it is done.
import QtQuick
import Quickshell

ShellRoot {
  FloatingWindow {
    implicitWidth: 405; implicitHeight: 819
    Main { id: main; anchors.fill: parent; live: true }
  }
  function find(x) { if (x.objectName === "takeback") return x; for (const c of x.children) { const f = find(c); if (f) return f } return null }
  property int ticks: 0
  property int pressed: 0
  Timer {
    interval: 200; running: true; repeat: true
    onTriggered: {
      const b = find(main.dossier)
      if (++ticks > 60) { console.log("PRESS FAILED", b ? b.label : "no button"); Qt.exit(1) }
      if (main.tab !== 3) { main.tab = 3; return }
      if (!main.dossier.r || !b || !b.visible) return
      if (pressed === 0) { if (!/UNDO THE REPAIR/.test(b.label)) return; b.tapped(); pressed = 1 }
      else if (pressed === 1) { if (!/SURE/.test(b.label)) { console.log("PRESS FAILED", b.label); Qt.exit(1) } b.tapped(); pressed = 2; if (!/PUTTING/.test(b.label) || b.on) { console.log("PRESS FAILED", b.label); Qt.exit(1) } }
      else if (/WAS UNDONE/.test(b.label) && !b.on) { console.log("PRESS DONE"); Qt.exit(0) }
    }
  }
}
