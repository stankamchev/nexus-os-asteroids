import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Services.Pam

Scope {
  id: root
  property string entry: ""
  property string message: ""
  property bool letters: false
  property bool pad: false
  property string next: "" // what to open after unlocking
  property int unread: 0
  property var pop: null
  property int popMore: 0
  signal unlocked(string next)
  readonly property bool secure: session.secure
  // The lock screen keeps the shape it starts with, so a turned screen goes
  // upright first. It locks after 0.4 s even if that never finishes.
  property bool turned: false
  property bool waiting: false
  // The PIN only comes with a swipe up from the bottom, and goes away with the light.
  property string hint: ""
  function tell(t, then) { hint = t; next = then || ""; hintTimer.restart() }
  Timer { id: hintTimer; interval: 3500; onTriggered: { root.hint = ""; if (!root.pad) root.next = "" } }
  function rest() { pad = false; letters = false; entry = ""; message = ""; next = ""; hint = "" }
  function lock() { if (session.locked) rest(); if (session.locked || waiting) return; if (turned) { waiting = true; upright.restart() } else now() }
  onTurnedChanged: if (waiting && !turned) now()
  Timer { id: upright; interval: 400; onTriggered: if (root.waiting) root.now() }
  function now() { waiting = false; upright.stop(); if (!session.locked) { rest(); session.locked = true; Sys.locked = true } }
  function submit() { if (entry !== "" && !pam.active) { message = "CHECKING"; if (!pam.start()) { message = "LOCK SERVICE ERROR"; entry = "" } } }

  PamContext {
    id: pam
    // Tests use their own rules, so they never count as wrong PINs.
    configDirectory: Sys.demo ? Quickshell.env("NEXUS_TEST_PAM") : "/etc/pam.d"
    config: "nexus-lock"
    onResponseRequiredChanged: if (responseRequired) { respond(root.entry); root.entry = "" }
    onCompleted: result => {
      root.entry = ""
      if (result === PamResult.Success) { root.message = ""; session.locked = false; Sys.locked = false; root.unlocked(root.next) }
      else root.message = result === PamResult.MaxTries ? "TOO MANY TRIES" : "WRONG PIN"
    }
    onError: { root.entry = ""; root.message = "LOCK SERVICE ERROR" }
  }

  WlSessionLock {
    id: session
    WlSessionLockSurface {
      id: face
      color: Theme.base
      Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
      Rectangle { anchors.fill: parent; color: root.pad ? "#B8100E0C" : "#4D100E0C" }
      Icon { x: 24; y: 15; code: 0xF033E; font.pixelSize: 15 }
      Label { x: 44; y: 16; text: "NEXUS // LOCKED"; font.pixelSize: 12; color: Theme.amber }
      Label { anchors.right: parent.right; anchors.rightMargin: 24; y: 16; font.pixelSize: 12; color: Theme.amber; text: Sys.tech + "  BAT " + Sys.battery + "%" + (Sys.charging ? "+" : "") }
      Item {
        // On top, but it only watches: buttons under the finger still work.
        anchors.fill: parent; z: 20; visible: !(Calls.shown !== null && !Calls.hidden) && !Alarms.up
        PointHandler {
          id: finger
          readonly property real up: point.pressPosition.y - point.position.y
          readonly property bool low: point.pressPosition.y > face.height - 130
          property bool sent: false
          onUpChanged: {
            if (!active || sent) return
            if (!root.pad && low && up > 70) { sent = true; root.hint = ""; root.pad = true }
            else if (root.pad && !root.letters && up < -150) { sent = true; root.rest() }
          }
          onActiveChanged: if (!active) sent = false
        }
      }
      Frame {
        id: clockBox
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.pad ? 70 : parent.height * 0.29; width: 330; height: 138; fill: "#40161718"; arm: 34
        Rectangle { anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 6 } width: 100; height: 1; color: Theme.dim }
        Rectangle { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 6 } width: 100; height: 1; color: Theme.dim }
        Column {
          anchors.centerIn: parent
          Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatTime(clock.date, "HH:mm"); font.pixelSize: 62; lineHeight: 0.95 }
          Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(clock.date, "ddd d MMM").toUpperCase(); font.pixelSize: 16 }
        }
      }
      VolumeBar { visible: Sys.volumeShown; anchors.horizontalCenter: parent.horizontalCenter; y: 56; z: 10 }
      Frame {
        visible: !root.pad
        anchors { left: parent.left; right: parent.right; margins: 22 }
        y: parent.height * 0.585; height: 100
        Label { x: 17; y: 13; text: "AGENT // STANDBY"; color: Theme.amber; font.pixelSize: 14 }
        Wave { x: parent.width - 76; y: 12; height: 18; count: 30; spacing: 0.6 }
        Rectangle { x: 17; y: 36; width: parent.width - 34; height: 1; color: "#66907040" }
        Label { x: 17; y: 46; text: "> " + root.unread + " notification" + (root.unread === 1 ? "" : "s"); }
        Label { x: 17; y: 69; text: "> Sys " + (Sys.failed ? "degraded" : "nominal") + " \u2014 " + Sys.temp + "\u00b0C | " + Sys.failed + " errors" }
      }
      Ring {
        visible: !root.pad
        anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.725; width: 128; height: 128
        Icon { anchors.centerIn: parent; code: 0xF0237; font.pixelSize: 50 }
        MouseArea { anchors.fill: parent; onClicked: root.tell("FINGERPRINT IS NOT SET UP YET") }
      }
      Label { visible: !root.pad; anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 26; text: root.hint || "SWIPE UP FOR PIN"; font.pixelSize: 12; color: Theme.amber }
      Tap { visible: !root.pad; anchors { left: parent.left; bottom: parent.bottom; leftMargin: 24; bottomMargin: 26 } width: 48; height: 48; code: 0xF036C; onClicked: { root.tell("SWIPE UP TO OPEN THE AGENT", "agent") } }
      Tap { visible: !root.pad; anchors { right: parent.right; bottom: parent.bottom; rightMargin: 24; bottomMargin: 26 } width: 48; height: 48; code: 0xF0100; onClicked: { root.tell("SWIPE UP TO OPEN THE CAMERA", "camera") } }
      Column {
        visible: root.pad
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.letters ? 330 : 40
        spacing: 12
        Label { anchors.horizontalCenter: parent.horizontalCenter; height: 18; text: root.message || "AUTH // ENTER PIN"; font.pixelSize: 13; color: root.message && root.message !== "CHECKING" ? Theme.warn : Theme.amber }
        Label { anchors.horizontalCenter: parent.horizontalCenter; height: 24; visible: !root.letters; text: "\u25cf".repeat(root.entry.length) || " "; font.pixelSize: 16; color: Theme.amber }
        Frame {
          visible: root.letters; width: 280; height: 44; arm: 14
          TextInput {
            anchors { fill: parent; margins: 12 }
            color: Theme.text; echoMode: TextInput.Password; focus: root.letters
            font.family: Theme.mono; font.pixelSize: 16
            text: root.entry
            onTextEdited: root.entry = text
            onAccepted: root.submit()
          }
        }
        Grid {
          visible: !root.letters
          columns: 3; spacing: 12
          Repeater {
            model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "DEL", "0", "OK"]
            Button {
              required property string modelData
              width: 90; height: 64; text: modelData; size: modelData.length > 1 ? 14 : 25
              on: modelData === "OK"
              onClicked: {
                if (modelData === "OK") root.submit()
                else if (modelData === "DEL") root.entry = root.entry.slice(0, -1)
                else if (!pam.active) { root.entry += modelData; root.message = "" }
              }
              onHeld: if (modelData === "DEL") root.entry = ""
            }
          }
        }
        Row {
          anchors.horizontalCenter: parent.horizontalCenter; spacing: 12
          Button { width: 141; height: 38; text: "BACK"; onClicked: root.rest() }
          Button { width: 141; height: 38; text: root.letters ? "123" : "ABC"; onClicked: { root.letters = !root.letters; root.entry = "" } }
        }
      }
      Rectangle { anchors { bottom: parent.bottom; bottomMargin: 9; horizontalCenter: parent.horizontalCenter } width: 118; height: 3; radius: 2; color: Theme.text }
      PopCard { visible: root.pop !== null && !root.pad; closed: true; n: root.pop; more: root.popMore; anchors.horizontalCenter: parent.horizontalCenter; y: 50; width: 389; onTapped: root.tell("SWIPE UP TO READ IT") }
      Loader { anchors.fill: parent; active: Calls.shown !== null && !Calls.hidden; sourceComponent: CallView {} }
      Button { visible: Calls.hidden && Calls.shown !== null; anchors.horizontalCenter: parent.horizontalCenter; y: 40; width: 190; height: 30; size: 12; on: true; text: "CALL " + Calls.time(Calls.current); onClicked: Calls.hidden = false }
      Loader { anchors.fill: parent; active: Alarms.up; sourceComponent: AlarmView {} }
    }
  }
  SystemClock { id: clock; precision: SystemClock.Minutes; enabled: Sys.screenOn }
}
