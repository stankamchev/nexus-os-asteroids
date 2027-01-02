import QtQuick
import Quickshell
import QtQuick.Shapes

// Something rings. Used over apps and inside the lock screen.
Item {
  id: root
  readonly property var what: Alarms.ringing
  readonly property string kind: what && what.kind ? what.kind : "alarm"
  readonly property bool wide: width > height
  Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
  Rectangle { anchors.fill: parent; color: "#B3100C0A" }
  MouseArea { anchors.fill: parent }
  Label { x: 24; y: 16; font.pixelSize: 12; color: Theme.amber; text: root.kind.toUpperCase() + " // RINGING" }
  Column {
    y: parent.height * (root.wide ? 0.06 : 0.12); x: 24; width: (root.wide ? parent.width / 2 : parent.width) - 48; spacing: 10
    Icon { anchors.horizontalCenter: parent.horizontalCenter; code: root.kind === "timer" ? 0xF051B : root.kind === "reminder" ? 0xF009E : 0xF0020; font.pixelSize: 44 }
    Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatTime(clock.date, "HH:mm"); font.pixelSize: 96; lineHeight: 0.95 }
    Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(clock.date, "ddd d MMM").toUpperCase(); font.pixelSize: 16; color: Theme.amber }
    Item { width: 1; height: 8 }
    Label {
      objectName: "name"
      width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; maximumLineCount: root.wide ? 3 : 6; font.pixelSize: text.length > 60 ? 19 : 24; textFormat: Text.PlainText
      text: root.what ? root.what.name || (root.kind === "timer" ? "Time is up" : "") : ""
    }
  }
  Column {
    anchors { horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: root.wide ? root.width / 4 : 0; bottom: parent.bottom; bottomMargin: root.wide ? 30 : 56 }
    spacing: 24
    Label { anchors.horizontalCenter: parent.horizontalCenter; visible: Alarms.failed; width: 340; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; font.pixelSize: 15; color: Theme.warn; text: "The alarm program does not answer." }
    Button { objectName: "snooze"; anchors.horizontalCenter: parent.horizontalCenter; width: 250; height: 64; size: 18; text: Alarms.failed ? "HIDE THIS" : "SNOOZE"; onClicked: Alarms.failed ? Alarms.putAway() : Alarms.tell("snooze") }
    // Held, not slid: cloth in a pocket slides over the glass all the time, but
    // seldom rests on one spot, and a sleepy thumb needs no direction.
    Item {
      id: stop
      property real held: 0
      anchors.horizontalCenter: parent.horizontalCenter; width: 164; height: 164
      Rectangle { anchors { fill: parent; margins: 8 } radius: width / 2; color: press.pressed ? "#66D99B4E" : "#CC161718"; border { width: 2; color: Theme.dim } }
      Shape {
        anchors.fill: parent; preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeWidth: 7; strokeColor: Theme.amber; fillColor: "transparent"; capStyle: ShapePath.FlatCap
          PathAngleArc { centerX: 82; centerY: 82; radiusX: 76; radiusY: 76; startAngle: -90; sweepAngle: 360 * stop.held } }
      }
      Column {
        anchors.centerIn: parent; spacing: 4
        Label { anchors.horizontalCenter: parent.horizontalCenter; text: "STOP"; font { pixelSize: 34; bold: true } color: Theme.amber }
        Label { anchors.horizontalCenter: parent.horizontalCenter; text: "HOLD"; font.pixelSize: 13 }
      }
      NumberAnimation { id: fill; target: stop; property: "held"; from: 0; to: 1; duration: 800; onFinished: if (stop.held === 1) Alarms.tell("stop") }
      function drop() { fill.stop(); stop.held = 0 }
      MouseArea { id: press; objectName: "stop"; anchors.fill: parent; preventStealing: true; onPressed: fill.restart(); onReleased: stop.drop(); onCanceled: stop.drop(); onPositionChanged: m => { if (Math.hypot(m.x - 82, m.y - 82) > 90) stop.drop() } }
    }
  }
  SystemClock { id: clock; precision: SystemClock.Minutes; enabled: root.visible && Sys.screenOn }
}
