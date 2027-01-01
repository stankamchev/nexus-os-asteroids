pragma Singleton
import Quickshell
import Quickshell.Io
import QtQuick

// The helper that touches the files. The screens only ask and listen.
Singleton {
  id: root
  property bool ready: false
  property string home: ""
  property int count: 0
  property var waiting: ({})
  property var early: []
  signal news(var m)
  function ask(what, args, then) {
    const id = ++count
    waiting[id] = then || (() => {})
    const line = JSON.stringify(Object.assign({ id: id, do: what }, args || {})) + "\n"
    if (ready) helper.write(line); else early.push(line)
    return id
  }
  Process {
    id: helper
    running: true; stdinEnabled: true
    command: (Quickshell.env("NEXUS_FILES_HELPER") || "/usr/lib/nexus-files/helper").split(" ")
    stdout: SplitParser {
      onRead: line => {
        let m; try { m = JSON.parse(line) } catch (e) { return }
        if (m.event === "ready") { root.home = m.home; root.ready = true; for (const l of root.early) helper.write(l); root.early = [] }
        if (m.event) { root.news(m); return }
        const then = root.waiting[m.id]; delete root.waiting[m.id]; if (then) then(m)
      }
    }
    onExited: { // should never happen: start again and let every question end
      const w = root.waiting; root.waiting = {}; root.ready = false
      for (const k in w) w[k]({ ok: false, code: "helper", error: "That was interrupted. Please look before you try again." })
      again.start()
    }
  }
  Timer { id: again; interval: 800; onTriggered: helper.running = true }
}
