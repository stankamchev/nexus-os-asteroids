import QtQuick
import QtQuick.Shapes

Shape {
  id: s
  property real long: 14
  property real round: 6
  readonly property real w: width - 1
  readonly property real h: height - 1
  preferredRendererType: Shape.CurveRenderer
  ShapePath {
    strokeColor: Theme.amber; strokeWidth: 2; fillColor: "transparent"; capStyle: ShapePath.FlatCap
    PathSvg { path: `M1 ${s.long}V${1 + s.round}Q1 1 ${1 + s.round} 1H${s.long}M${s.w - s.long + 1} 1H${s.w - s.round}Q${s.w} 1 ${s.w} ${1 + s.round}V${s.long}M${s.w} ${s.h - s.long + 1}V${s.h - s.round}Q${s.w} ${s.h} ${s.w - s.round} ${s.h}H${s.w - s.long + 1}M${s.long} ${s.h}H${1 + s.round}Q1 ${s.h} 1 ${s.h - s.round}V${s.h - s.long + 1}` }
  }
}
