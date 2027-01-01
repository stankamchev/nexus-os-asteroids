import QtQuick

Canvas {
  width: 34; height: 34
  onPaint: {
    const c = getContext("2d"), k = width / 34; c.reset(); c.scale(k, k); c.fillStyle = "#D99B4E"
    c.beginPath(); c.moveTo(17, 1); c.lineTo(33, 33); c.quadraticCurveTo(25, 28, 21.5, 27); c.quadraticCurveTo(22, 19, 17, 19); c.quadraticCurveTo(12, 19, 12.5, 27); c.quadraticCurveTo(9, 28, 1, 33); c.closePath(); c.fill()
  }
}
