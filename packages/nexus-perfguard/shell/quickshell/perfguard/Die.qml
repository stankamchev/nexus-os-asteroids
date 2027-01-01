import QtQuick

// The SM7635 drawn as a chip. Hot blocks glow and send out contour rings.
Item {
  id: root
  property var snap: null
  property bool live: false
  readonly property var s: snap ? snap.soc : null
  readonly property var b: snap ? snap.battery : null
  function t(k) { return s && s.temp[k] !== undefined ? s.temp[k] : null }
  function deg(k) { const v = t(k); return v === null ? "--\u00b0C" : v.toFixed(0) + "\u00b0C" }
  function warm(k) { const v = t(k); return v === null ? 0 : (v - 38) / 22 }
  readonly property real dx: (width - 158) / 2
  // x, y, w, h on the die; side and height of the callout; what it says
  // (power has no block of its own: it is drawn from the edge of the die)
  readonly property var blocks: [
    { n: "CPU 8C", r: [0, 0, 94, 74], h: Math.max(warm("cpu"), s ? s.cpu.load / 130 : 0), left: true, y: 6, a: s ? Math.max(...s.cpu.clusters.map(c => c.mhz)) + " MHz" : "--", b: deg("cpu") + " \u00b7 " + (s ? s.cpu.load.toFixed(0) : "-") + "%" },
    { n: "A810 GPU", r: [98, 0, 60, 74], h: Math.max(warm("gpu"), s && s.gpu.mhz > 900 ? 0.7 : 0), left: false, y: 6, a: s ? s.gpu.mhz + " MHz" : "--", b: deg("gpu") + " \u00b7 " + (s ? s.fps.drawn.toFixed(0) : "-") + " FPS" },
    { n: "RAM", r: [0, 78, 50, 50], h: Math.max(warm("ram"), s ? (s.ram.used / s.ram.total - 0.7) * 3 : 0), left: true, y: 57, a: s ? s.ram.used.toFixed(1) + "/" + s.ram.total.toFixed(0) + " GB" : "--", b: deg("ram") + " \u00b7 Z" + (s ? s.ram.swap.toFixed(1) : "-") },
    { n: "NPU", r: [54, 78, 46, 50], h: warm("npu"), left: true, y: 108, a: "HEXAGON", b: deg("npu") },
    { n: "MODEM", r: [104, 78, 54, 50], h: warm("modem"), left: false, y: 57, a: "5G", b: deg("modem") },
    { n: "UFS", r: [0, 132, 76, 46], h: s ? (s.io.read + s.io.write) / 250 : 0, left: true, y: 159, a: s ? (s.io.read + s.io.write).toFixed(1) + " MB/s" : "--", b: s ? s.io.mhz + " MHz" : "" },
    { n: "LPASS", r: [80, 132, 78, 46], h: 0, left: false, y: 108, a: "AUDIO/SENSE", b: "no sensor" },
    { n: "POWER", r: null, h: b && b.ma > 1200 ? 0.6 : 0, left: false, y: 159, a: b && b.ma ? (b.mw / 1000).toFixed(2) + " W" : "PLUGGED IN", b: b && b.ma ? "-" + b.ma + " mA" : "no drain" }
  ]
  property int phase: 0
  readonly property bool stressed: blocks.some(x => x.h > 0.45)
  // The rings move one step with each reading: a hot phone must not pay for an animation.
  onSnapChanged: if (live && stressed) phase = (phase + 1) % 12
  Canvas {
    id: traces
    anchors.fill: parent
    onWidthChanged: requestPaint()
    onPaint: {
      const c = getContext("2d"), X = root.dx, Y = 10
      c.reset()
      c.fillStyle = "#90101516"; c.fillRect(X - 9, Y - 5, 176, 190)
      c.strokeStyle = "#a0506a6c"; c.lineWidth = 1; c.strokeRect(X - 8.5, Y - 4.5, 175, 189)
      c.fillStyle = "#70D99B4E"
      for (let i = 0; i < 22; i++) { c.fillRect(X - 5 + i * 8, Y - 9, 3, 4); c.fillRect(X - 5 + i * 8, Y + 185, 3, 4) }
      c.strokeStyle = "#9cD99B4E"; c.fillStyle = "#D99B4E"
      for (const b of root.blocks) {
        const [x, y, w, h] = b.r || [0, 168, 172, 20], side = b.left ? X - 9 : X + 167, to = b.left ? 88 : root.width - 88
        // The inner block leaves the die through the gap below its neighbour.
        const from = b.left ? X + x + 5 : X + x + w - 5, sy = Math.max(Y + y + 7, Math.min(Y + y + h - 7, b.y + 9)) + 0.5
        const mid = (side + to) / 2 + (b.y % 3) * 2
        c.beginPath(); c.moveTo(from, sy); c.lineTo(mid, sy); c.lineTo(mid, b.y + 8.5); c.lineTo(to, b.y + 8.5); c.stroke()
        c.beginPath(); c.arc(from, sy, 2, 0, 2 * Math.PI); c.fill()
      }
    }
  }
  Repeater {
    model: 8
    Item {
      id: blk
      required property int index
      readonly property var m: root.blocks[index]
      readonly property bool hot: m.h > 0.45
      Rectangle {
        id: box
        visible: blk.m.r !== null
        readonly property var r: blk.m.r || [0, 0, 0, 0]
        x: root.dx + r[0]; y: 10 + r[1]; width: r[2]; height: r[3]
        radius: 2; color: Qt.alpha(Theme.heat(blk.m.h), 0.78); border.width: 1; border.color: blk.hot ? Theme.gold : "#8c7F9A9C"
        // circuit texture
        Repeater { model: 3; Rectangle { required property int index; x: 5; y: box.height - 7 - index * 5; width: box.width * (0.7 - index * 0.16); height: 1; color: "#507F9A9C" } }
        Repeater {
          model: blk.hot ? 3 : 0
          Rectangle {
            required property int index
            readonly property real k: ((root.phase + index * 4) % 12) / 12
            anchors.centerIn: parent
            width: parent.width * (0.25 + 0.95 * k); height: parent.height * (0.25 + 0.95 * k)
            radius: 8 + 10 * k; color: "transparent"; border.width: 1.5; border.color: Theme.gold; opacity: 0.85 * (1 - k)
          }
        }
        Head { anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 5 } text: blk.m.n; font.pixelSize: 12; color: blk.hot ? "#1a1408" : Theme.gold }
      }
      Column {
        x: blk.m.left ? 0 : root.width - 84; y: blk.m.y - 1; width: 84
        Head { width: parent.width; text: blk.m.n; font.pixelSize: 11; color: Theme.amber }
        Txt { width: parent.width; text: blk.m.a; font.pixelSize: 11 }
        Txt { width: parent.width; text: blk.m.b; font.pixelSize: 10; color: blk.hot ? Theme.amber : Theme.mist }
      }
    }
  }
}
