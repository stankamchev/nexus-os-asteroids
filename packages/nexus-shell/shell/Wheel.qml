import QtQuick

// Numbers on a wheel: flick it, or tap the one above or below.
PathView {
  id: root
  property int count: 24
  readonly property int value: currentIndex
  function start(v) { highlightMoveDuration = 0; currentIndex = v; highlightMoveDuration = 200 }
  width: 120; height: 180; clip: true
  model: count; pathItemCount: 5
  preferredHighlightBegin: 0.5; preferredHighlightEnd: 0.5; highlightRangeMode: PathView.StrictlyEnforceRange
  snapMode: PathView.SnapToItem; flickDeceleration: 400; highlightMoveDuration: 200
  path: Path { startX: root.width / 2; startY: -60; PathLine { x: root.width / 2; y: 240 } }
  delegate: Item {
    id: one
    required property int index
    readonly property bool mid: PathView.isCurrentItem
    width: root.width; height: 60
    Label { anchors.centerIn: parent; text: String(one.index).padStart(2, "0"); font.pixelSize: one.mid ? 50 : 32; color: one.mid ? Theme.text : Theme.amber; opacity: one.mid ? 1 : 0.55 }
    MouseArea { anchors.fill: parent; onClicked: root.currentIndex = one.index }
  }
}
