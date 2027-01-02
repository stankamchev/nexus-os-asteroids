import QtQuick

// The loop a fault goes through: static Amber Noir HUD circular instrument.
Item {
  id: root
  property int solved: 0
  property int total: 0
  property int open: 0
  property bool healing: true
  readonly property real cx: Math.round(width / 2) - 6
  readonly property real cy: Math.round(height / 2)
  onSolvedChanged: art.requestPaint()
  onTotalChanged: art.requestPaint()
  onOpenChanged: art.requestPaint()
  onHealingChanged: art.requestPaint()
  onWidthChanged: art.requestPaint()
  onHeightChanged: art.requestPaint()

  Canvas {
    id: art
    anchors.fill: parent
    onPaint: {
      const c = getContext("2d")
      const x = root.cx, y = root.cy
      const q = Math.PI / 2
      const rLoop = 52
      const rTick = 46.5
      const rProg = 41.5
      const rHub = 39.5
      c.reset()

      // 1. Dark radial-tinted inner dial background
      const dial = c.createRadialGradient(x, y - 8, 4, x, y, rHub)
      dial.addColorStop(0.0, "rgba(56, 42, 24, 0.42)")
      dial.addColorStop(0.62, "rgba(18, 22, 24, 0.88)")
      dial.addColorStop(1.0, "rgba(11, 14, 16, 0.96)")
      c.fillStyle = dial
      c.beginPath(); c.arc(x, y, rHub, 0, Math.PI * 2); c.fill()

      // Subtle inner bezel hairline
      c.lineWidth = 0.9
      c.strokeStyle = "rgba(217, 155, 78, 0.22)"
      c.beginPath(); c.arc(x, y, rHub - 0.5, 0, Math.PI * 2); c.stroke()

      // 2. Calibrated perimeter tick ring between progress arc and loop track
      c.lineWidth = 0.75
      c.strokeStyle = "rgba(127, 154, 156, 0.22)"
      c.beginPath(); c.arc(x, y, rTick, 0, Math.PI * 2); c.stroke()
      for (let k = 0; k < 48; k++) {
        const ang = k * (Math.PI * 2 / 48)
        const major = k % 4 === 0
        const r0 = rTick - (major ? 2.0 : 1.0)
        const r1 = rTick + (major ? 2.0 : 1.0)
        c.lineWidth = major ? 1.0 : 0.7
        c.strokeStyle = major ? "rgba(217, 155, 78, 0.34)" : "rgba(127, 154, 156, 0.22)"
        c.beginPath()
        c.moveTo(x + r0 * Math.cos(ang), y + r0 * Math.sin(ang))
        c.lineTo(x + r1 * Math.cos(ang), y + r1 * Math.sin(ang))
        c.stroke()
      }

      // 3. Subtle diagonal outer instrument brackets (clear of the 4 cardinal labels)
      for (let i = 0; i < 4; i++) {
        const a = -q + i * q
        const on = i < 2 || root.healing
        const rOut = rLoop + 6.5
        c.lineWidth = 0.9
        c.strokeStyle = on ? "rgba(217, 155, 78, 0.30)" : "rgba(80, 106, 108, 0.24)"
        c.beginPath(); c.arc(x, y, rOut, a + 0.36, a + q - 0.36); c.stroke()
        // Fine end ticks on each diagonal bracket
        for (const e of [a + 0.36, a + q - 0.36]) {
          c.beginPath()
          c.moveTo(x + (rOut - 2.2) * Math.cos(e), y + (rOut - 2.2) * Math.sin(e))
          c.lineTo(x + (rOut + 1.0) * Math.cos(e), y + (rOut + 1.0) * Math.sin(e))
          c.stroke()
        }
      }

      // 4. Four glowing feedback-loop arcs + integrated directional arrowheads
      for (let i = 0; i < 4; i++) { // DETECT at top, then clockwise
        const a = -q + i * q
        const on = i < 2 || root.healing
        const a0 = a + 0.16, a1 = a + q - 0.16
        c.lineCap = "round"
        if (on) {
          c.lineWidth = 8.5; c.strokeStyle = "rgba(217, 155, 78, 0.12)"
          c.beginPath(); c.arc(x, y, rLoop, a0, a1); c.stroke()
          c.lineWidth = 4.2; c.strokeStyle = "rgba(217, 155, 78, 0.28)"
          c.beginPath(); c.arc(x, y, rLoop, a0, a1); c.stroke()
        }
        c.lineWidth = 1.7; c.strokeStyle = on ? "#F0C27A" : "rgba(80, 106, 108, 0.45)"
        c.beginPath(); c.arc(x, y, rLoop, a0, a1); c.stroke()

        // Sleek clockwise arrowhead centered on the diagonal midpoint of the loop arc
        const mid = a + q * 0.5
        const mx = x + rLoop * Math.cos(mid)
        const my = y + rLoop * Math.sin(mid)
        const dir = mid + q // clockwise tangent angle
        const tipX = mx + 3.8 * Math.cos(dir), tipY = my + 3.8 * Math.sin(dir)
        const backX = mx - 3.2 * Math.cos(dir), backY = my - 3.2 * Math.sin(dir)
        const nx = -Math.sin(dir), ny = Math.cos(dir)
        c.beginPath()
        c.moveTo(tipX, tipY)
        c.lineTo(backX + 3.3 * nx, backY + 3.3 * ny)
        c.lineTo(mx - 1.2 * Math.cos(dir), my - 1.2 * Math.sin(dir))
        c.lineTo(backX - 3.3 * nx, backY - 3.3 * ny)
        c.closePath()
        c.fillStyle = on ? "#F7DDA8" : "#5a7577"
        c.fill()
      }

      // 5. Four refined glowing stage nodes at the 4 compass points
      for (let i = 0; i < 4; i++) {
        const a = -q + i * q
        const on = i < 2 || root.healing
        const nx = x + rLoop * Math.cos(a)
        const ny = y + rLoop * Math.sin(a)
        if (on) {
          const glow = c.createRadialGradient(nx, ny, 1, nx, ny, 9.5)
          glow.addColorStop(0.0, "rgba(240, 194, 122, 0.40)")
          glow.addColorStop(1.0, "rgba(217, 155, 78, 0.0)")
          c.fillStyle = glow
          c.beginPath(); c.arc(nx, ny, 9.5, 0, Math.PI * 2); c.fill()
        }
        c.fillStyle = "#121517"
        c.lineWidth = 1.6
        c.strokeStyle = on ? "#F0C27A" : "#506a6c"
        c.beginPath(); c.arc(nx, ny, 5.0, 0, Math.PI * 2); c.fill(); c.stroke()
        c.fillStyle = on ? "#FFF0CC" : "#506a6c"
        c.beginPath(); c.arc(nx, ny, 2.0, 0, Math.PI * 2); c.fill()
      }

      // 6. Inner progress track + glowing solved arc
      c.lineCap = "butt"
      c.lineWidth = 3.0
      c.strokeStyle = "rgba(43, 62, 66, 0.85)"
      c.beginPath(); c.arc(x, y, rProg, 0, Math.PI * 2); c.stroke()
      if (root.total > 0 && root.solved > 0) {
        const frac = Math.min(1, Math.max(0, root.solved / root.total))
        const end = -q + Math.PI * 2 * frac
        c.lineCap = frac < 1 ? "round" : "butt"
        c.lineWidth = 6.5; c.strokeStyle = "rgba(217, 155, 78, 0.24)"
        c.beginPath(); c.arc(x, y, rProg, -q, end); c.stroke()
        c.lineWidth = 3.0; c.strokeStyle = "#F2C97D"
        c.beginPath(); c.arc(x, y, rProg, -q, end); c.stroke()
      }
    }
  }

  // Inner hub: crisp Arch emblem + count + solved percentage, comfortably inside rHub = 39.5
  Arch {
    x: root.cx - width / 2
    y: root.cy - 30
    width: 22; height: 22
  }
  Head {
    x: root.cx - width / 2
    y: root.cy - 5
    text: root.total ? root.total + (root.total > 1 ? " CASES" : " CASE") : "NO CASES"
    font.pixelSize: 13
    color: Theme.gold
  }
  Head {
    x: root.cx - width / 2
    y: root.cy + 10
    text: root.total ? Math.round(100 * root.solved / root.total) + "% SOLVED" : "ALL QUIET"
    font.pixelSize: 10
    color: Theme.amber
  }

  // Four stage labels positioned cleanly OUTSIDE the instrument with uniform radial clearance
  Head {
    x: root.cx - width / 2
    y: root.cy - 74
    text: "DETECT"
    font.pixelSize: 10
    color: Theme.amber
  }
  Head {
    x: root.cx + 62
    y: root.cy - height / 2
    text: "DIAGNOSE"
    font.pixelSize: 10
    color: Theme.amber
  }
  Head {
    x: root.cx - width / 2
    y: root.cy + 62
    text: "PATCH"
    font.pixelSize: 10
    color: root.healing ? Theme.amber : Theme.mist
  }
  Head {
    x: root.cx - 62 - width
    y: root.cy - height / 2
    text: "VERIFY"
    font.pixelSize: 10
    color: root.healing ? Theme.amber : Theme.mist
  }
}
