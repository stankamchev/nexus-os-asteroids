import QtQuick
import QtQuick.Window
import QtQuick.Shapes

// The part of the blurred wallpaper that lies behind a panel. Live blur in the
// compositor costs a whole refresh per frame, and the wallpaper never moves.
// wallpaper-blur.jpg is Hyprland's own blur of wallpaper.jpg: size 6, 2 passes.
// All panels share one picture at half size; a blur has no detail to lose.
Item {
  id: root
  property real screenY: 0   // where this window starts on the screen
  property real cut: 0       // corner size
  property bool round: false // rounded corners instead of 45 degree ones
  // Every parent is read here, so it follows when one of them moves.
  readonly property point at: { let x = 0, y = screenY; for (let i = root; i; i = i.parent) { x += i.x; y += i.y } return Qt.point(x, y) }
  // fillItem is laid out by its pixels: 540 of them are 540 / scale wide. Screen's own number is rounded (3 for 2.667).
  readonly property real scaling: (Window.window ? Window.window.devicePixelRatio : 0) || Screen.devicePixelRatio
  Image { id: whole; visible: false; width: 405; height: 897; sourceSize: Qt.size(540, 1196); source: Theme.wallpaperBlur }
  Shape {
    anchors.fill: parent; visible: whole.status === Image.Ready
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      id: p
      readonly property real w: root.width
      readonly property real h: root.height
      readonly property real r: root.cut
      readonly property real c: root.round ? 0 : root.cut / 2
      strokeWidth: -1; fillItem: whole
      fillTransform: PlanarTransform.fromAffineMatrix(405 * root.scaling / 540, 0, 0, 897 * root.scaling / 1196, -root.at.x, -root.at.y)
      startX: r; startY: 0
      PathLine { x: p.w - p.r; y: 0 }
      PathQuad { x: p.w; y: p.r; controlX: p.w - p.c; controlY: p.c }
      PathLine { x: p.w; y: p.h - p.r }
      PathQuad { x: p.w - p.r; y: p.h; controlX: p.w - p.c; controlY: p.h - p.c }
      PathLine { x: p.r; y: p.h }
      PathQuad { x: 0; y: p.h - p.r; controlX: p.c; controlY: p.h - p.c }
      PathLine { x: 0; y: p.r }
      PathQuad { x: p.r; y: 0; controlX: p.c; controlY: p.c }
    }
  }
}
