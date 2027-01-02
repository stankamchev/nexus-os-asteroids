import QtQuick

// "Core equilibrium": three blades around the score, on a compass scale. At the ideal they
// fill the slate outline; each draws in as its part of the phone drifts away from it.
// Painted once for each change one can see, never by a clock.
Item {
  id: root
  property var score: null
  property string cpuText
  property string storeText
  property string heatText
  readonly property var axes: score ? score.axes : null
  function pen(names) { return axes ? Math.round(25 * Math.max(...names.map(n => axes[n].penalty))) / 25 : 0 } // steps one can see
  readonly property real cpu: pen(["cpu"])
  readonly property real store: pen(["mem", "ram", "io", "fps"])
  readonly property real heat: pen(["gpu", "temp", "ma"])
  onCpuChanged: art.requestPaint()
  onStoreChanged: art.requestPaint()
  onHeatChanged: art.requestPaint()
  // The ring; the tips reach a fifth further. Room is left for the glow and the degrees.
  readonly property real ring: Math.min(width / 2 - 21, (height - 19) / 2.2)
  readonly property real cx: width / 2
  readonly property real cy: 5 + 1.2 * ring
  readonly property real core: 0.61 * ring
  Canvas {
    id: art
    anchors.fill: parent
    onPaint: {
      const c = getContext("2d"), cx = root.cx, cy = root.cy, R = root.ring, core = root.core
      c.reset()
      const full = R * 1.2
      const line = (color, width) => { c.strokeStyle = color; c.lineWidth = width; c.stroke() }
      const circle = r => { c.beginPath(); c.arc(cx, cy, r, 0, 2 * Math.PI) }
      const ray = (a, r0, r1) => { c.moveTo(cx + r0 * Math.cos(a), cy + r0 * Math.sin(a)); c.lineTo(cx + r1 * Math.cos(a), cy + r1 * Math.sin(a)) }

      // The scale: rings, a tick every 5 degrees, a spoke every 30, the cross
      circle(R); c.fillStyle = "#28101a1d"; c.fill(); line("#a07F9A9C", 0.8)
      circle(R * 0.8); line("#3c7F9A9C", 0.6)
      c.beginPath(); for (let i = 0; i < 72; i++) if (i % 6) ray(i * Math.PI / 36, R * 0.93, R * 0.97); line("#907F9A9C", 0.6)
      c.beginPath(); for (let i = 0; i < 12; i++) ray(i * Math.PI / 6, core, R * 0.9); line("#307F9A9C", 0.6)
      c.beginPath(); for (let i = 0; i < 12; i++) ray(i * Math.PI / 6, R * 0.91, R * (i % 3 ? 1.05 : 1.03)); line("#c0D99B4E", 0.9)
      // From the scale to the three names
      c.beginPath()
      c.moveTo(cx + R * 0.5, cy - R * 0.93); c.lineTo(cx + R * 0.62, cy - R * 1.13); c.lineTo(cx + R * 0.76, cy - R * 1.13)
      for (const s of [-1, 1]) { c.moveTo(cx + s * R * 0.62, cy + R * 0.85); c.lineTo(cx + s * R * 0.7, cy + R * 0.93); c.lineTo(cx + s * R * 0.78, cy + R * 0.93) }
      line("#807F9A9C", 0.7)

      // A blade points along its axis; both edges sweep in to the tip alike. A short one is slimmer, so it stays a point.
      const blade = (a, tip) => {
        const p = (along, side) => [cx + along * Math.cos(a) - side * Math.sin(a), cy + along * Math.sin(a) + side * Math.cos(a)]
        const foot = core * 1.05, w = 0.3 + 0.28 * (tip - core) / (full - core), x = foot * Math.cos(w), y = foot * Math.sin(w), bend = x + (tip - x) * 0.42
        c.beginPath(); c.moveTo(...p(x, -y))
        c.quadraticCurveTo(...p(bend, -y * 0.36), ...p(tip, 0))
        c.quadraticCurveTo(...p(bend, y * 0.36), ...p(x, y))
        c.arc(cx, cy, foot, a + w, a - w, true)
        c.closePath()
      }
      const at = [-Math.PI / 2, Math.PI * 5 / 6, Math.PI / 6], drift = [root.cpu, root.store, root.heat]
      c.miterLimit = 20
      for (let i = 0; i < 3; i++) {
        const tip = core + (full - core) * (1 - 0.85 * Math.min(1, drift[i]))
        blade(at[i], full); c.fillStyle = "#b0213237"; c.fill(); line("#907F9A9C", 0.8)
        const g = c.createLinearGradient(cx + core * Math.cos(at[i]), cy + core * Math.sin(at[i]), cx + tip * Math.cos(at[i]), cy + tip * Math.sin(at[i]))
        g.addColorStop(0, "#48B87A34"); g.addColorStop(1, "#b0E9AF62")
        blade(at[i], tip); c.fillStyle = g; c.fill()
        c.lineJoin = "round"; for (const w of [9, 7, 5.2, 3.6, 2.2]) line("#16F0B060", w)
        c.lineJoin = "miter"; line("#F4C888", 1)
      }

      // The dark core and its double halo
      const d = c.createRadialGradient(cx, cy, 0, cx, cy, core)
      d.addColorStop(0, "#ff1b2022"); d.addColorStop(0.7, "#ff121617"); d.addColorStop(1, "#ff0b0e0f")
      circle(core); c.fillStyle = d; c.fill()
      for (const w of [10, 8, 6, 4.2, 2.6]) line("#18F0B060", w)
      line("#F0B060", 1.2)
      circle(core * 0.92); line("#70D99B4E", 0.7)
    }
  }
  Repeater {
    model: [[60, "60"], [90, "90"], [180, "180"], [270, "270"]]
    Txt {
      required property var modelData
      readonly property real a: modelData[0] * Math.PI / 180
      x: root.cx + (root.ring + (modelData[0] === 180 ? 8 : 12)) * Math.sin(a) - width / 2
      y: root.cy - (root.ring + 8) * Math.cos(a) - height / 2
      text: modelData[1]; font.pixelSize: 7; color: Theme.mist
    }
  }
  Txt { anchors.right: parent.right; y: 1; horizontalAlignment: Text.AlignRight; text: "CPU\n" + root.cpuText; font.pixelSize: 9; color: root.cpu > 0.3 ? Theme.alarm : Theme.mist }
  Txt { anchors.bottom: parent.bottom; text: "I/O\n" + root.storeText; font.pixelSize: 9; color: root.store > 0.3 ? Theme.alarm : Theme.mist }
  Txt { anchors { right: parent.right; bottom: parent.bottom } horizontalAlignment: Text.AlignRight; text: "HEAT\n" + root.heatText; font.pixelSize: 9; color: root.heat > 0.3 ? Theme.alarm : Theme.mist }
  Column {
    x: root.cx - width / 2; y: root.cy - height / 2
    Head { anchors.horizontalCenter: parent.horizontalCenter; text: root.score ? root.score.score + " / 100" : "--"; font.pixelSize: text.length > 8 ? 12 : 14 }
    Head { anchors.horizontalCenter: parent.horizontalCenter; text: "IDEAL DRIFT"; font.pixelSize: 9; color: Theme.mist }
    Head { anchors.horizontalCenter: parent.horizontalCenter; text: root.score ? root.score.drift + "%" : ""; font.pixelSize: 13; color: root.score && root.score.score < 80 ? Theme.alarm : Theme.gold }
  }
}
