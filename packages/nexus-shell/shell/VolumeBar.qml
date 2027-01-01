import QtQuick

// Shown for a moment when a volume key is pressed; it can be dragged too.
Frame {
  id: root
  readonly property bool muted: Sys.sink && Sys.sink.audio ? Sys.sink.audio.muted : false
  readonly property int percent: Math.round(Sys.volume * 100)
  width: 320; height: 76; fill: "#F0161718"; arm: 20
  Icon { x: 18; y: 25; font.pixelSize: 24; code: root.muted || root.percent === 0 ? 0xF075F : root.percent < 40 ? 0xF057F : root.percent < 75 ? 0xF0580 : 0xF057E }
  Label { x: 58; y: 13; text: root.muted ? "VOLUME // MUTED" : "VOLUME"; color: Theme.amber; font.pixelSize: 13 }
  Label { anchors { right: parent.right; rightMargin: 18 } y: 9; text: root.percent + "%"; font.pixelSize: 18 }
  Rectangle {
    id: track
    x: 58; y: 44; width: parent.width - 76; height: 8; radius: 4; color: "#66504840"
    Rectangle { width: parent.width * Math.min(1, Sys.volume); height: 8; radius: 4; color: root.muted ? Theme.dim : Theme.amber }
  }
  MouseArea {
    anchors { fill: parent; leftMargin: 58; rightMargin: 18; topMargin: 30 }
    preventStealing: true
    function at(x) { Sys.setVolume(Math.max(0, Math.min(1, x / width))); Sys.showVolume() }
    onPressed: m => at(m.x)
    onPositionChanged: m => at(m.x)
  }
}
