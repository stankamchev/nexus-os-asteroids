pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// The line to faultguardd: questions with answers, and news while watched.
Singleton {
  id: root
  property bool watching: false
  property var snap: null
  property string problem: ""
  property int newCase: 0
  signal caseDone(int n, string note)
  property var waiting: ({})
  property int serial: 0

  function ask(method, params, done) {
    if (!sock.connected) { if (done) done(null, "faultguardd is not running"); return }
    const id = ++serial
    waiting[id] = done || (() => {})
    sock.write(JSON.stringify({ id: id, method: method, params: params || {} }) + "\n")
    sock.flush()
  }
  function tune() { if (sock.connected) ask(watching ? "subscribe" : "unsubscribe") }
  onWatchingChanged: tune()

  Socket {
    id: sock
    path: Quickshell.env("FAULTGUARD_SOCKET") || "/run/faultguard/faultguard.sock"
    connected: true
    onConnectedChanged: {
      if (connected) { root.problem = ""; root.ask("get_snapshot", {}, r => { if (r) root.snap = r }); root.tune() }
      else {
        root.problem = "faultguardd is not running"
        const w = root.waiting; root.waiting = ({})
        for (const k in w) w[k](null, root.problem)
      }
    }
    parser: SplitParser {
      onRead: line => {
        let m
        try { m = JSON.parse(line) } catch (e) { return }
        if (m.event === "snapshot") root.snap = m.data
        else if (m.event === "case") root.newCase = m.case
        else if (m.event === "done") root.caseDone(m.case, m.note)
        else if (m.id in root.waiting) { const f = root.waiting[m.id]; delete root.waiting[m.id]; f(m.error ? null : m.result, m.error || "") }
      }
    }
  }
  Timer { interval: 3000; repeat: true; running: !sock.connected; onTriggered: { sock.connected = false; sock.connected = true } }
}
