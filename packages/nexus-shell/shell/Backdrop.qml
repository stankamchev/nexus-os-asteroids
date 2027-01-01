import QtQuick

// The part of the blurred wallpaper that lies behind a panel, painted once. Live
// blur in the compositor costs a whole refresh per frame, and the wallpaper never
// moves. wallpaper-blur.jpg is Hyprland's own blur of wallpaper.jpg: size 6, 2 passes.
Canvas {
  id: root
  property real screenY: 0   // where this window starts on the screen
  property real cut: 0       // corner size
  property bool round: false // rounded corners instead of 45 degree ones
  readonly property string picture: Theme.wallpaperBlur
  // Every parent is read here, so it is painted again when one of them moves.
  readonly property point at: { let x = 0, y = screenY; for (let i = root; i; i = i.parent) { x += i.x; y += i.y } return Qt.point(x, y) }
  onAtChanged: requestPaint()
  onImageLoaded: requestPaint()
  Component.onCompleted: if (picture) loadImage(picture)
  onPaint: {
    const c = getContext("2d"), w = width, h = height, r = cut, k = round ? 0 : cut / 2
    c.reset()
    if (!picture || !isImageLoaded(picture)) return
    c.beginPath()
    c.moveTo(r, 0); c.lineTo(w - r, 0); c.quadraticCurveTo(w - k, k, w, r)
    c.lineTo(w, h - r); c.quadraticCurveTo(w - k, h - k, w - r, h)
    c.lineTo(r, h); c.quadraticCurveTo(k, h - k, 0, h - r)
    c.lineTo(0, r); c.quadraticCurveTo(k, k, r, 0)
    c.closePath(); c.clip()
    c.drawImage(picture, -at.x, -at.y, 405, 897)
  }
}
