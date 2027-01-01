import QtQuick

// "Core equilibrium": three blades around the score. At the ideal they fill the
// slate outline; each shrinks as its part of the phone drifts away from it.
Item {
  id: root
  property var score: null
  readonly property var axes: score ? score.axes : null
  function pen(names) { return axes ? Math.round(25 * Math.max(...names.map(n => axes[n].penalty))) / 25 : 0 } // steps one can see
  readonly property real cpu: pen(["cpu"])
  readonly property real store: pen(["mem", "ram", "io", "fps"])
  readonly property real heat: pen(["gpu", "temp", "ma"])
  onCpuChanged: art.requestPaint()
  onStoreChanged: art.requestPaint()
  onHeatChanged: art.requestPaint()
  Canvas {
    id: art
    anchors.fill: parent
    onPaint: {
      const c = getContext("2d"), cx = width / 2, cy = height / 2 + 6, R = Math.min(width, height) / 2 - 2
      c.reset()
      // instrument scale
      for (let i = 0; i < 72; i++) {
        const a = i * Math.PI / 36, r0 = R * (i % 9 ? 0.86 : 0.8)
        c.strokeStyle = i % 9 ? "#70506a6c" : "#b0D99B4E"; c.lineWidth = 1
        c.beginPath(); c.moveTo(cx + r0 * Math.cos(a), cy + r0 * Math.sin(a)); c.lineTo(cx + R * 0.9 * Math.cos(a), cy + R * 0.9 * Math.sin(a)); c.stroke()
      }
      c.strokeStyle = "#60506a6c"
      for (const r of [0.9, 0.66]) { c.beginPath(); c.arc(cx, cy, R * r, 0, 2 * Math.PI); c.stroke() }
      c.beginPath(); c.moveTo(cx - R, cy); c.lineTo(cx + R, cy); c.moveTo(cx, cy - R); c.lineTo(cx, cy + R); c.stroke()
      const core = R * 0.5
      const blade = (a, len) => {
        const p = (r, d) => [cx + r * Math.cos(a + d), cy + r * Math.sin(a + d)]
        c.beginPath()
        const k = Math.max(0, (len - core) / (R * 1.02 - core)), up = f => core + (len - core) * f
        c.moveTo(...p(len, 0))
        c.lineTo(...p(up(0.52), 0.2))        // the notch of the Arch logo,
        c.lineTo(...p(up(0.44), 0.2 - 0.07 * k)) // gone when the blade is
        c.lineTo(...p(core * 1.03, 0.9))
        c.arc(cx, cy, core * 1.03, a + 0.9, a - 0.9, true)
        c.closePath()
      }
      const full = R * 1.02, at = [-Math.PI / 2, Math.PI * 5 / 6, Math.PI / 6], drift = [root.cpu, root.store, root.heat]
      for (let i = 0; i < 3; i++) {
        blade(at[i], full); c.fillStyle = "#a02B3E42"; c.fill(); c.strokeStyle = "#8c7F9A9C"; c.lineWidth = 1; c.stroke()
        blade(at[i], core + (full - core) * (1 - 0.9 * drift[i]))
        c.fillStyle = "#70D99B4E"; c.fill()
        c.strokeStyle = "#30F0B060"; c.lineWidth = 6; c.stroke(); c.strokeStyle = "#50F0B060"; c.lineWidth = 3; c.stroke()
        c.strokeStyle = "#F4C888"; c.lineWidth = 1.2; c.stroke()
      }
      c.fillStyle = "#f0121516"; c.beginPath(); c.arc(cx, cy, core, 0, 2 * Math.PI); c.fill()
      c.strokeStyle = "#40F0B060"; c.lineWidth = 5; c.stroke(); c.strokeStyle = "#D99B4E"; c.lineWidth = 1.5; c.stroke()
    }
  }
  Column {
    anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter; verticalCenterOffset: 6 }
    Head { anchors.horizontalCenter: parent.horizontalCenter; text: root.score ? root.score.score + " / 100" : "--"; font.pixelSize: 14 }
    Txt { anchors.horizontalCenter: parent.horizontalCenter; text: "DRIFT"; font.pixelSize: 9; color: Theme.amber }
    Head { anchors.horizontalCenter: parent.horizontalCenter; text: root.score ? root.score.drift + "%" : ""; font.pixelSize: 13; color: root.score && root.score.score < 80 ? Theme.alarm : Theme.gold }
  }
}
