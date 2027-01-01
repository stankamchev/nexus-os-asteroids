// Loads the whole app without a screen, visits every tab and saves pictures.
import QtQuick
import Quickshell

ShellRoot {
  FloatingWindow {
    implicitWidth: 405; implicitHeight: 819; color: "#0c1113"
    Main { id: main; anchors.fill: parent; live: true }
  }
  property int step: 0
  readonly property bool calm: Quickshell.env("CALM") !== null && Quickshell.env("CALM") !== ""
  function shown(n) {
    if (n <= 4) main.tab = n
    else if (n === 5) { main.modules.pick = "KERNEL"; main.tab = 3 }
    else if (n === 6) {
      main.tab = 2; main.crashes.drawer = true
      main.crashes.answer = "**Most likely cause** (fairly sure): the sound service stopped because a Bluetooth device vanished while it was being set up.\n\nIt started again by itself a moment later. If it keeps happening, the sound service should be updated.\n\nFIX: no"
    } else if (n === 9) { main.log.learned = true; main.tab = 4 }
    else if (n === 10) { main.tab = 2; if (!calm) known.start() }
    else if (n === 11) { main.hub.confirm = true; main.tab = 1 }
    else if (n === 8) { main.crashes.drawer = false; main.crashes.offline = false; main.crashes.show(2) }
    else if (n === 7) { main.crashes.answer = ""; main.crashes.offline = true; main.crashes.trouble = "No internet right now. The report is saved and can be sent later." }
  }
  Timer { id: known; interval: 700; onTriggered: { main.crashes.c = Object.assign({}, main.crashes.c, { status: "OPEN", repair: null, known: { case: 2, repeat: true, exact: true, good: 2, bad: 0, commands: ["x"], changed: [], note: "The key refresh started before the phone was online. It now waits for the network." } }); main.crashes.fix() } } // after the screen loaded its own
  Timer {
    interval: 1400; running: true; repeat: true
    onTriggered: {
      const n = ++step
      if (Link.problem || !Link.snap) { console.log("ERROR: no data", Link.problem); Qt.exit(1); return }
      if (n === 2 && !calm && !main.crashes.c) { console.log("ERROR: no case is shown"); Qt.exit(1); return }
      if (n > 11) { console.log("SHOTS DONE"); Qt.exit(0); return }
      main.grabToImage(r => { r.saveToFile(Quickshell.env("SHOTS") + "/tab" + n + ".png"); shown(n + 1) }, Qt.size(810, 1638))
    }
  }
}
