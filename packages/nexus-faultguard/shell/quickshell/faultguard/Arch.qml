import QtQuick

// Authentic, crisp Arch Linux emblem in Amber Noir gold/amber gradient.
Canvas {
  width: 34; height: 34
  onWidthChanged: requestPaint()
  onHeightChanged: requestPaint()
  onPaint: {
    const c = getContext("2d")
    c.reset()
    c.save()
    c.scale(width / 100, height / 100)

    function trace() {
      c.beginPath()
      c.moveTo(50.0, 4.0)
      // Right outer slope with subtle Arch notch
      c.bezierCurveTo(54.2, 15.2, 59.8, 28.4, 66.4, 41.5)
      c.bezierCurveTo(63.0, 39.9, 59.8, 38.7, 56.8, 38.1)
      c.bezierCurveTo(60.8, 40.8, 64.8, 43.8, 68.8, 47.4)
      c.bezierCurveTo(77.2, 63.4, 85.8, 79.6, 94.0, 95.0)
      // Bottom-right foot into central arch cutout
      c.bezierCurveTo(82.4, 88.2, 72.8, 84.2, 62.4, 82.2)
      c.bezierCurveTo(63.2, 78.6, 63.4, 74.4, 62.8, 70.2)
      c.bezierCurveTo(61.8, 60.4, 56.8, 55.2, 50.0, 55.2)
      c.bezierCurveTo(43.2, 55.2, 38.2, 60.4, 37.2, 70.2)
      c.bezierCurveTo(36.6, 74.4, 36.8, 78.6, 37.6, 82.2)
      // Bottom-left foot to sharp wing tip
      c.bezierCurveTo(27.2, 84.2, 17.6, 88.2, 6.0, 95.0)
      // Left outer slope with subtle Arch notch
      c.bezierCurveTo(15.2, 77.6, 24.8, 57.6, 34.4, 37.6)
      c.bezierCurveTo(37.6, 39.6, 40.8, 41.2, 43.4, 42.0)
      c.bezierCurveTo(40.2, 39.0, 37.8, 36.0, 36.2, 33.4)
      c.bezierCurveTo(41.2, 22.8, 45.8, 12.8, 50.0, 4.0)
      c.closePath()
    }

    // Tight warm amber halo
    trace()
    c.lineJoin = "round"
    c.lineWidth = 4.2
    c.strokeStyle = "rgba(217, 155, 78, 0.14)"
    c.stroke()

    // Warm metallic gold-to-amber vertical gradient fill
    const g = c.createLinearGradient(50, 4, 50, 95)
    g.addColorStop(0.0, "#F9E0AA")
    g.addColorStop(0.46, "#E4A754")
    g.addColorStop(1.0, "#B8762E")
    trace()
    c.fillStyle = g
    c.fill()

    // Razor-sharp hairline gold rim
    trace()
    c.lineJoin = "miter"
    c.miterLimit = 6
    c.lineWidth = 1.1
    c.strokeStyle = "rgba(255, 240, 204, 0.45)"
    c.stroke()

    c.restore()
  }
}
