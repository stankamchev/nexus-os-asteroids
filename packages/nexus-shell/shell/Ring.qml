import QtQuick

// Targeting ring; with wave it shows the voice trace, which moves while live
Item {
  id: root
  property bool wave: false
  property bool live: false
  property real level: -1 // how loud it is, 0 to 1; -1: nothing is measured, the trace moves by itself
  property real loud: 0
  onLiveChanged: { loud = 0; trace.requestPaint() }
  property real phase: 0
  Canvas {
    anchors.fill: parent
    onPaint: {
      const c = getContext("2d"), r = width / 2 - 2, big = width > 200
      c.reset(); if (r <= 0) return
      c.translate(width / 2, height / 2)
      const arc = (q, w, a) => { c.globalAlpha = a; c.lineWidth = w; c.beginPath(); c.arc(0, 0, q, 0, 2 * Math.PI); c.stroke() }
      c.fillStyle = "#99161718"; c.beginPath(); c.arc(0, 0, r * 0.88, 0, 2 * Math.PI); c.fill()
      c.strokeStyle = Theme.amber
      if (big) arc(r * 0.95, 1, 0.5)
      arc(r * 0.87, big ? 3 : 2, 1); arc(r * 0.74, 1, 0.6)
      if (big) { arc(r * 0.37, 1, 0.45); arc(r * 0.18, 1, 0.45) }
      c.lineWidth = 1
      for (let i = 0; i < 72; i++) {
        const a = i * Math.PI / 36, m = i % 6 === 0
        c.globalAlpha = m ? 0.9 : 0.5; c.beginPath()
        c.moveTo(Math.cos(a) * r * (m ? 0.92 : 0.8), Math.sin(a) * r * (m ? 0.92 : 0.8))
        c.lineTo(Math.cos(a) * r * (m ? 1 : 0.84), Math.sin(a) * r * (m ? 1 : 0.84)); c.stroke()
      }
      if (big) { c.globalAlpha = 0.35; for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4; c.beginPath(); c.moveTo(Math.cos(a) * r * 0.18, Math.sin(a) * r * 0.18); c.lineTo(Math.cos(a) * r * 0.72, Math.sin(a) * r * 0.72); c.stroke() } }
    }
  }
  Canvas {
    id: trace
    anchors.fill: parent; visible: root.wave
    onPaint: {
      const c = getContext("2d"), r = width / 2 * 0.56, high = root.live && root.level >= 0 ? 0.03 + 0.3 * root.loud : 0.17
      c.reset(); c.translate(width / 2, height / 2); c.strokeStyle = "#F2B560"; c.lineWidth = 1.6; c.beginPath()
      for (let i = 0; i <= 540; i++) {
        const a = i / 540 * 2 * Math.PI, e = Math.pow(Math.abs(Math.sin(a * 6 + root.phase)), 4)
        const q = r * (1 + (0.02 + high * e) * Math.sin(i * 2.1 + root.phase * 5))
        i ? c.lineTo(Math.cos(a) * q, Math.sin(a) * q) : c.moveTo(q, 0)
      }
      c.stroke()
    }
  }
  Timer { interval: 60; repeat: true; running: root.wave && root.live && root.visible; onTriggered: { root.phase += 0.12; root.loud = Math.max(root.level, root.loud * 0.7); trace.requestPaint() } }
}
