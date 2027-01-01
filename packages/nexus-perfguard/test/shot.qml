// Loads the whole app without a screen, visits every tab and saves pictures.
import QtQuick
import Quickshell

ShellRoot {
  FloatingWindow {
    implicitWidth: 405; implicitHeight: 819; color: "#0c1113"
    Main { id: main; anchors.fill: parent; live: true }
  }
  property int step: 0
  function shown(n) {
    if (n <= 3) main.tab = n
    else if (n === 4) { main.tab = 2; main.topology.list = true }
    else if (n === 7) { main.tab = 1; main.overview.byApp = true }
    else if (n === 6) Link.ask("close_case", { case: main.dossier.r.case, force: true, note: "Waydroid gets less processor time now." }, (r, e) => { if (e) console.log("NO DATA", e) })
    else {
      main.tab = 3; main.dossier.drawer = true
      main.dossier.answer = "**Most likely cause** (fairly sure): a network service inside Waydroid keeps retrying a lost connection. That keeps one processor core busy and drains the battery.\n\nIt needs fixing. The smallest change is to give Waydroid less processor time. Android apps may open a little slower while other things are busy.\n\nFIX: yes"
    }
  }
  Timer {
    interval: 1400; running: true; repeat: true
    onTriggered: {
      const n = ++step
      if (Link.problem || !Link.snap) { console.log("NO DATA", Link.problem); Qt.exit(1); return }
      if (n === 8 && main.dossier.r) { console.log("ERROR: the case is still shown"); Qt.exit(1); return }
      if (n > 7) { console.log("SHOTS DONE"); Qt.exit(0); return }
      main.grabToImage(r => { r.saveToFile(Quickshell.env("SHOTS") + "/tab" + n + ".png"); shown(n + 1) }, Qt.size(810, 1638))
    }
  }
}
