import QtQuick

// 30 seconds on three tracks, and a fourth if something was scrolled, with a playhead to drag.
Item {
  id: root
  property var points: []
  property int at: 0
  readonly property var p: points[at] || null
  readonly property int peak: { let b = 0; const bad = x => x.fps === undefined || x.fps === null ? 999 : x.fps
    points.forEach((x, i) => { if (moved ? bad(x) < bad(points[b]) : x.psi > points[b].psi) b = i }); return b }
  onPeakChanged: at = peak
  readonly property bool moved: points.some(x => x.fps !== undefined && x.fps !== null)
  readonly property int rows: moved ? 4 : 3
  onPointsChanged: { film.requestPaint(); Qt.callLater(() => root.at = root.peak) }
  function px(t) { return 46 + (width - 54) * (1 + t / 30) }
  Canvas {
    id: film
    anchors.fill: parent
    onWidthChanged: requestPaint()
    onPaint: {
      const c = getContext("2d"), w = width, pts = root.points
      c.reset()
      c.fillStyle = "#ff0e1112"; c.fillRect(0, 0, w, height)
      c.fillStyle = "#60D99B4E"
      for (let x = 4; x < w - 4; x += 10) { c.fillRect(x, 3, 5, 3); c.fillRect(x, height - 6, 5, 3) } // perforation
      const h = (height - 20) / root.rows
      const power = pts.some(p => p.mw)
      const tracks = [[p => p.psi, 20], [p => power ? p.mw : p.gpu, power ? 3000 : 1050], [p => p.temp, 50, 25]]
      if (root.moved) tracks.push([p => p.fps, 120])
      tracks.forEach(([f, top, low], i) => {
        const y0 = 10 + i * h, lo = low || 0, hi = Math.max(top, ...pts.map(p => f(p) || 0))
        c.strokeStyle = "#50506a6c"; c.lineWidth = 1; c.strokeRect(46.5, y0 + 1.5, w - 55, h - 3)
        if (pts.length < 2) return
        const y = p => y0 + h - 4 - (h - 9) * Math.max(0, (f(p) || 0) - lo) / (hi - lo)
        for (const [width, col] of [[5, "#28F0B060"], [1.4, i === 2 ? "#E0694A" : "#F0C27A"]]) {
          c.lineWidth = width; c.strokeStyle = col; c.beginPath()
          let on = false
          // No scrolling, no line: a still screen draws nothing.
          pts.forEach(p => { const v = f(p); if (i === 3 && (v === undefined || v === null)) { on = false; return }
            const x = root.px(p.t); if (on) c.lineTo(x, y(p)); else { c.moveTo(x - (i === 3 ? 3 : 0), y(p)); c.lineTo(x, y(p)) } on = true }); c.stroke()
        }
      })
    }
  }
  Repeater {
    model: root.p ? [["PSI", root.p.psi + "%"], [root.p.mw ? "PWR" : "GPU", root.p.mw ? (root.p.mw / 1000).toFixed(1) + "W" : root.p.gpu], ["TEMP", root.p.temp + "\u00b0"]].concat(root.moved ? [["FPS", root.p.fps === undefined || root.p.fps === null ? "-" : root.p.fps]] : []) : []
    Column { required property var modelData; required property int index; x: 5; y: (root.moved ? 11 : 14) + index * (root.height - 20) / root.rows
      Head { text: modelData[0]; font.pixelSize: 11; color: Theme.amber } Txt { text: modelData[1]; font.pixelSize: 9 } }
  }
  Rectangle {
    visible: root.p !== null
    x: root.p ? root.px(root.p.t) : 0; y: 8; width: 1.5; height: parent.height - 16; color: "#FFE2AE"
    Rectangle { readonly property real want: -width / 2; x: Math.max(46 - parent.x, Math.min(root.width - 8 - parent.x - width, want)); y: -2; width: tag.width + 8; height: 15; color: Theme.amber
      Head { id: tag; anchors.centerIn: parent; font.pixelSize: 11; color: "#1a1408"; text: root.p ? "T" + Math.round(root.p.t) + "s" + (root.at === root.peak ? " PEAK" : "") : "" } }
  }
  MouseArea {
    anchors.fill: parent; preventStealing: true
    function pick(x) { let b = 0; root.points.forEach((p, i) => { if (Math.abs(root.px(p.t) - x) < Math.abs(root.px(root.points[b].t) - x)) b = i }); root.at = b }
    onPressed: m => pick(m.x)
    onPositionChanged: m => pick(m.x)
  }
}
