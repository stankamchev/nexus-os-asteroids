pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// What nexus-alarm tells: what rings now, and what comes next
Singleton {
  id: root
  property string away: "" // put away by hand, because the program did not answer
  readonly property var ringing: ring.value && "" + ring.value.id + "/" + ring.value.at !== away ? ring.value : null
  // A phone call comes first.
  readonly property bool up: ringing !== null && !(Calls.shown !== null && !Calls.hidden)
  readonly property real next: soon.value && soon.value.alarm ? soon.value.alarm * 1000 : 0
  property bool lit: false      // keeps the phone awake and lit, but not for ever
  property bool failed: false
  signal rang()
  signal changed()
  onRingingChanged: {
    failed = false; lit = ringing !== null; patience.stop()
    if (ringing) { tooLong.restart(); rang() } else tooLong.stop()
  }
  onNextChanged: changed()
  function tell(what) { if (!teller.running) { failed = false; teller.command = ["nexus-alarm", what]; teller.running = true; patience.restart() } }
  function putAway() { away = ringing.id + "/" + ringing.at }
  // "07:00", and the day too if it is not within a day
  function when(t) { const d = new Date(t); return (t - Date.now() > 86400000 ? Qt.formatDate(d, "ddd ").toUpperCase() : "") + Qt.formatTime(d, "HH:mm") }
  StateFile { id: ring; folder: "nexus-alarm"; name: "ringing.json" }
  StateFile { id: soon; folder: "nexus-alarm"; name: "next.json" }
  Process { id: teller }
  Timer { id: patience; interval: 4000; onTriggered: root.failed = root.ringing !== null } // the file going away is the only answer that counts
  Timer { id: tooLong; interval: 600000; onTriggered: root.lit = false }
}
