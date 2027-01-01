import QtQuick

// The loop a fault goes through.
Item {
  id: root
  property int solved: 0
  property int total: 0
  property int open: 0
  property bool healing: true
  onSolvedChanged: art.requestPaint()
  onTotalChanged: art.requestPaint()
  onOpenChanged: art.requestPaint()
  Canvas {
    id: art
    anchors.fill: parent
    onPaint: {
      const c = getContext("2d"), x = width / 2 - 6, y = height / 2, r = 53, q = Math.PI / 2
      c.reset()
      for (let i = 0; i < 4; i++) { // detect at the top, then clockwise
        const a = -q + i * q, on = i < 2 || root.healing
        for (const [w, col] of [[7, on ? "#30D99B4E" : "#00000000"], [2, on ? "#D99B4E" : "#50506a6c"]]) {
          c.lineWidth = w; c.strokeStyle = col; c.beginPath(); c.arc(x, y, r, a + 0.13, a + q - 0.13); c.stroke()
        }
        c.lineWidth = 1; c.strokeStyle = on ? "#C0D99B4E" : "#60506a6c"; c.beginPath(); c.arc(x, y, r + 13, a + 0.42, a + 1.0); c.stroke() // arrow
        const e = a + 1.0, ex = x + (r + 13) * Math.cos(e), ey = y + (r + 13) * Math.sin(e), t = e + q
        c.beginPath(); c.moveTo(ex - 6 * Math.cos(t - 0.5), ey - 6 * Math.sin(t - 0.5)); c.lineTo(ex, ey); c.lineTo(ex - 6 * Math.cos(t + 0.5), ey - 6 * Math.sin(t + 0.5)); c.stroke()
        const nx = x + r * Math.cos(a), ny = y + r * Math.sin(a)
        c.fillStyle = "#161718"; c.lineWidth = 2; c.strokeStyle = on ? "#F0C27A" : "#506a6c"; c.beginPath(); c.arc(nx, ny, 7, 0, 7); c.fill(); c.stroke()
        c.fillStyle = on ? "#F0C27A" : "#506a6c"; c.beginPath(); c.arc(nx, ny, 3, 0, 7); c.fill()
      }
      c.lineWidth = 4; c.strokeStyle = "#802B3E42"; c.beginPath(); c.arc(x, y, 43, 0, 7); c.stroke()
      if (root.total) { c.strokeStyle = "#F0C27A"; c.beginPath(); c.arc(x, y, 43, -q, -q + 2 * Math.PI * root.solved / root.total); c.stroke() }
    }
  }
  Arch { anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: -6 } y: parent.height / 2 - 38; width: 26; height: 26 }
  Head { anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: -6 } y: parent.height / 2 - 8; text: root.total ? root.total + (root.total > 1 ? " CASES" : " CASE") : "NO CASES"; font.pixelSize: 15 }
  Head { anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: -6 } y: parent.height / 2 + 10; text: root.total ? Math.round(100 * root.solved / root.total) + "% SOLVED" : "ALL QUIET"; font.pixelSize: 13; color: Theme.amber }
  Head { anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: -6 } y: 4; text: "DETECT"; font.pixelSize: 11; color: Theme.amber }
  Head { anchors { right: parent.right; verticalCenter: parent.verticalCenter; verticalCenterOffset: 0 } text: "DIAGNOSE"; font.pixelSize: 11; color: Theme.amber }
  Head { anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: -6; bottom: parent.bottom; bottomMargin: 4 } text: "PATCH"; font.pixelSize: 11; color: root.healing ? Theme.amber : Theme.mist }
  Head { anchors { left: parent.left; verticalCenter: parent.verticalCenter; verticalCenterOffset: 0 } text: "VERIFY"; font.pixelSize: 11; color: root.healing ? Theme.amber : Theme.mist }
}
