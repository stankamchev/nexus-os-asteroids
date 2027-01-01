import QtQuick

// A day of battery drain next to the ideal, one point a minute.
Canvas {
  id: root
  property var points: []
  property real ideal: 250
  readonly property real most: Math.max(600, ...points.map(p => p[1])) * 1.1
  onPointsChanged: requestPaint()
  onWidthChanged: requestPaint()
  onPaint: {
    const c = getContext("2d"), w = width, h = height
    c.reset()
    c.strokeStyle = "#40506a6c"; c.lineWidth = 1; c.beginPath()
    for (let i = 0; i <= 12; i++) { const x = Math.round(i * (w - 1) / 12) + 0.5; c.moveTo(x, 0); c.lineTo(x, h) }
    for (let i = 0; i <= 3; i++) { const y = Math.round(i * (h - 1) / 3) + 0.5; c.moveTo(0, y); c.lineTo(w, y) }
    c.stroke()
    const y = v => h - 1 - (h - 4) * v / root.most
    c.fillStyle = "#b0F0D5A0"
    for (let x = 0; x < w; x += 6) c.fillRect(x, y(root.ideal), 3, 1)
    if (points.length < 2) return
    const t0 = points[0][0], span = Math.max(1, points[points.length - 1][0] - t0)
    const line = () => { c.beginPath(); points.forEach((p, i) => { const X = (p[0] - t0) / span * w; i ? c.lineTo(X, y(p[1])) : c.moveTo(X, y(p[1])) }) }
    line(); c.lineTo(w, h); c.lineTo(0, h); c.closePath(); c.fillStyle = "#38D99B4E"; c.fill()
    line(); c.strokeStyle = "#E8B66C"; c.lineWidth = 1.5; c.stroke()
  }
}
