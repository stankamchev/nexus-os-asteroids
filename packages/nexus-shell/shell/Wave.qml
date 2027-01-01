import QtQuick

// Small voice trace
Row {
  id: wave
  property int count: 25
  spacing: 1.5
  Repeater {
    model: wave.count
    Rectangle {
      required property int index
      readonly property real d: Math.abs(index - wave.count / 2) / (wave.count / 2)
      width: 1.5; height: Math.max(2, 18 * (1 - d) * (0.35 + 0.65 * Math.abs(Math.sin(index * 2.3))))
      anchors.verticalCenter: parent.verticalCenter; color: Theme.amber
    }
  }
}
