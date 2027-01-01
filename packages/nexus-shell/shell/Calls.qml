pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// The state nexus-calls reports, and its commands
Singleton {
  id: root
  property var calls: []
  property bool muted: false
  property bool speaker: false
  property bool near: false
  property bool hidden: false
  property double now: Date.now()
  readonly property var ringing: calls.find(c => c.state === "incoming") || null
  readonly property var current: calls.find(c => c.state === "active") || calls.find(c => c.state !== "incoming") || null
  readonly property var shown: ringing || current
  signal rang()
  function send(line) { if (proc.running) proc.write(line + "\n") }
  function title(c) { return c ? c.name || c.number || "Unknown number" : "" }
  function time(c) {
    if (!c || !c.since) return ""
    const s = Math.max(0, Math.floor((now - c.since) / 1000)), p = n => String(n).padStart(2, "0")
    return (s >= 3600 ? Math.floor(s / 3600) + ":" : "") + p(Math.floor(s / 60) % 60) + ":" + p(s % 60)
  }
  Timer { interval: 1000; repeat: true; triggeredOnStart: true; running: root.current !== null && Sys.screenOn; onTriggered: root.now = Date.now() }
  Process {
    id: proc
    command: ["nexus-calls"]
    running: true; stdinEnabled: true
    onExited: { root.calls = []; root.near = false; again.start() }
    stdout: SplitParser {
      onRead: line => {
        let s; try { s = JSON.parse(line) } catch (e) { return }
        if (s.network) return Sys.networkChanged()
        const before = root.ringing ? root.ringing.id : ""
        root.muted = s.muted; root.speaker = s.speaker; root.near = s.near; root.calls = s.calls
        if (!s.calls.length) root.hidden = false
        if (root.ringing && root.ringing.id !== before) { root.hidden = false; root.rang() }
      }
    }
  }
  Timer { id: again; interval: 1500; onTriggered: proc.running = true }
}
