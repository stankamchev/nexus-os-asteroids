import QtQuick
import Quickshell
import Quickshell.Io

Item {
  id: root
  property bool live: false
  property int want: 0       // case to open, 0 for the latest
  property var cases: []
  property var r: null
  property string note: ""
  property string answer: ""
  property string trouble: ""
  property bool sending: false
  property bool drawer: false
  readonly property int pos: r ? cases.findIndex(c => c.case === r.case) : -1
  readonly property var c: r ? r.culprit : null
  function pad(n) { return String(n).padStart(3, "0") }
  function show(n) { Link.ask("get_report", n ? { case: n } : {}, (x, e) => { if (x) { const other = !root.r || root.r.case !== x.case; root.r = x; if (other && !root.sending) { root.answer = ""; root.busy = ""; root.trouble = ""; root.drawer = false; saved.reload() } } else if (e !== "no such report" && e !== "no open case") root.note = e }) }
  function load() { Link.ask("list_reports", { limit: 60 }, x => { if (x) root.cases = x }); show(want) }
  onLiveChanged: if (live) load()
  onWantChanged: if (live) load()
  Connections { target: Link; function onNewCaseChanged() { if (root.live) Link.ask("list_reports", { limit: 60 }, x => { if (x) root.cases = x }) } }
  function finish() { Link.ask("close_case", { case: r.case, force: true, note: "closed by hand" }, (x, e) => { if (e) root.trouble = e }) }
  Connections {
    target: Link
    function onCaseDone(n, note) {
      root.note = "Case #" + root.pad(n) + " is done" + (note && note !== "closed by hand" ? ": " + note : ".")
      if (root.r && root.r.case === n) { root.want = 0; root.r = null; root.answer = root.trouble = ""; root.drawer = false }
      if (root.live) root.load()
    }
  }
  // The model ends with "FIX: yes" or "FIX: no". Anything else counts as a maybe.
  readonly property string verdict: { const m = answer.match(/^\W*FIX:\W*(yes|no)\W*$/im); return m ? m[1].toLowerCase() : "" }
  readonly property string plain: answer.replace(/^\W*FIX:.*$/gim, "").replace(/\*\*|^#+ /gm, "").trim()
  property string busy: "" // somebody else is repairing
  function fix() { if (mend.running) return; busy = ""; mend.command = ["perfguard", "fix", String(r.case), "--json"]; mend.running = true }
  Process { // the agent opens in its own window
    id: mend
    stdout: SplitParser { onRead: line => { try { const m = JSON.parse(line); if (m.event === "busy") root.busy = m.text } catch (e) { } } }
    stderr: SplitParser { onRead: line => root.busy = line }
  }
  FileView { // an answer that came earlier is still there
    id: saved
    path: root.r ? (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/perfguard/answers/answer-" + root.pad(root.r.case) + ".md" : ""
    printErrors: false
    onLoaded: if (!root.sending && !root.answer) root.answer = text()
  }
  Process {
    id: send
    stdout: SplitParser {
      onRead: line => {
        let m
        try { m = JSON.parse(line) } catch (e) { return }
        if (m.event === "text") root.answer += m.text
        else if (m.event === "error") root.trouble = m.text
        else if (m.event === "handoff") root.drawer = false // the agent opens by itself
      }
    }
    onExited: code => { root.sending = false; if (code && !root.trouble) root.trouble = "sending failed" }
  }
  function transmit() {
    answer = ""; trouble = ""; sending = true; drawer = true
    send.command = ["perfguard", "dispatch", String(r.case)]
    send.running = true
  }

  Panel { // nothing has gone wrong yet
    visible: root.r === null
    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
    height: 170; title: "BLACK-BOX // NO CASES"
    Txt { x: 12; y: 40; width: parent.width - 24; wrapMode: Text.Wrap; text: root.note || "Nothing has gone wrong for long enough to open a case. You can record the phone as it is now."; lineHeight: 1.25 }
    Key { x: 12; y: 118; width: parent.width - 24; height: 40; primary: true; label: "[ RECORD A CASE NOW ]"; onTapped: Link.ask("generate_report", {}, (x, e) => { if (x) { root.want = x.case; root.load() } else root.note = e }) }
  }

  Column {
    id: page
    visible: root.r !== null
    anchors.fill: parent
    spacing: 7
    Panel {
      width: parent.width; height: 62; lit: true
      Head { x: 12; y: 8; text: root.r ? "BLACK-BOX // CASE #" + root.pad(root.r.case) : ""; font.pixelSize: 18; color: Theme.amber }
      Txt { x: 12; y: 36; width: parent.width - 150; text: root.r ? root.r.kind + " \u00b7 " + root.r.time.slice(5, 16) : ""; font.pixelSize: 10; color: Theme.mist }
      Row { // the case number as bars
        x: 232; y: 11; spacing: 1
        Repeater { model: 24; Rectangle { required property int index; width: root.r && ((root.r.case * 2654435 + index * 40503) >> (index % 7)) & 1 ? 2 : 1; height: 16; color: index % 3 ? Theme.gold : "transparent" } }
      }
      Rectangle { x: 232; y: 34; width: stamp.width + 10; height: 17; rotation: -2; color: "transparent"; border.width: 1; border.color: Theme.alarm; Head { id: stamp; anchors.centerIn: parent; text: "REDACTED"; font.pixelSize: 11; color: Theme.alarm } }
      Row {
        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        Repeater {
          model: [["\u25c0", 1], ["\u25b6", -1]]
          Item { required property var modelData; readonly property int to: root.pos + modelData[1]; readonly property bool ok: root.pos >= 0 && to >= 0 && to < root.cases.length
            width: 36; height: 46
            Txt { anchors.centerIn: parent; text: modelData[0]; font.pixelSize: 15; color: Theme.amber; opacity: parent.ok ? 1 : 0.25 }
            MouseArea { anchors.fill: parent; enabled: parent.ok; onClicked: root.show(root.cases[parent.to].case) } }
        }
      }
    }
    Panel {
      width: parent.width; height: 196; title: "EVENT SEISMOGRAPH // 30 S"
      Film { x: 8; y: 32; width: parent.width - 16; height: 156; points: root.r ? root.r.seismograph : [] }
    }
    Panel {
      width: parent.width; height: takeback.visible ? 136 : 116; title: "SPECIMEN // " + (root.r ? root.r.title.toUpperCase() : "")
      Column {
        x: 12; y: 33; width: parent.width - 24; spacing: 4
        Repeater {
          model: !root.r ? [] : [
            ["SUSPECT", root.c ? root.c.name + (root.c.pid ? " \u00b7 PID " + root.c.pid : "") : "unknown"],
            ["UNIT", root.c ? root.c.unit : "-"],
            ["BASELINE", root.r.score.score + "/100 (" + root.r.score.drift + "%) \u00b7 " + root.r.value + " " + root.r.unit + ", limit " + root.r.limit],
            ["TRACE", root.r.scroll ? root.r.scroll.fps + " FPS \u00b7 longest hole " + root.r.scroll.longest_ms + " ms \u00b7 " + root.r.scroll.cause : root.r.standby && root.r.rule === "standby" ? root.r.standby.ma + " mA asleep \u00b7 ideal 65" : root.c ? root.c.wake + " wakes/s \u00b7 " + root.c.cpu + "% CPU" + (root.c.ma ? " \u00b7 ~" + root.c.ma + " mA" : "") + (root.r.processes.length ? " \u00b7 " + root.r.processes[0].wchan : "") : "-"]
          ].concat(root.r.after ? [["SINCE", root.r.after.text.replace(/^It began /, "").replace(/ the repair of .*$/, " a repair")]] : [])
          Row { required property var modelData; width: parent.width; spacing: 6; Txt { width: 66; text: modelData[0]; color: Theme.amber } Txt { width: parent.width - 72; text: modelData[1] } }
        }
      }
    }
    Panel { // the cartridge
      width: parent.width; height: page.height - y - (takeback.visible ? 106 : 53); title: "AI FIX PROMPT // REDACTED"
      Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: "[ MARK DONE ]"; color: Theme.amber; MouseArea { anchors { fill: parent; margins: -10 } onClicked: root.finish() } }
      Rectangle {
        anchors { fill: parent; margins: 8; topMargin: 33 } color: "#ff0e1112"; border.width: 1; border.color: "#90000000"
        Flickable {
          anchors { fill: parent; margins: 7 } contentHeight: payload.height; clip: true; boundsBehavior: Flickable.StopAtBounds
          Txt { id: payload; width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 10; lineHeight: 1.2; text: root.r ? root.r.prompt : "" }
        }
      }
    }
    Key { // it may come from a repair
      id: takeback
      objectName: "takeback"
      property int asked: 0 // the case whose repair was just taken back
      readonly property var a: root.r && root.r.after ? root.r.after : null
      property bool sure: false
      visible: a !== null; on: a !== null && !a.undone && asked !== a.case; width: parent.width; height: 46
      label: a === null ? "" : a.undone ? "THAT REPAIR WAS UNDONE" : asked === a.case ? "PUTTING IT BACK..." : sure ? "[ SURE? PUT IT BACK ]" : "[ UNDO THE REPAIR OF " + (a.who === "PERF_GUARD" ? "PERF" : "FAULT") + " CASE #" + root.pad(a.case) + " ]"
      onTapped: if (sure) { sure = false; asked = a.case; Quickshell.execDetached([a.who === "PERF_GUARD" ? "perfguard" : "faultguard", "undo", String(a.case)]); wait.left = 90; wait.restart() } else { sure = true; letgo.restart() }
      Timer { id: letgo; interval: 4000; onTriggered: takeback.sure = false }
      Timer { // look until it is done; after three minutes it was refused
        id: wait
        property int left: 0
        interval: 2000; repeat: true
        onTriggered: { if (--left <= 0 || takeback.a === null || takeback.a.undone) { stop(); takeback.asked = 0 } else root.show(root.r.case) }
      }
    }
    Row {
      width: parent.width; height: 46; spacing: 8
      Slide { width: parent.width - 96; height: 46; busy: root.sending; onSent: root.transmit() }
      Key {
        id: copy
        property bool done: false
        width: 88; height: 46; label: done ? "COPIED" : "[ COPY ]"
        onTapped: { Quickshell.execDetached(["wl-copy", "--", root.r.prompt]); done = true; back.restart() }
        Timer { id: back; interval: 1500; onTriggered: copy.done = false }
      }
    }
  }

  Panel { // the model's answer, over everything but the header
    id: sheet
    visible: root.r !== null && (root.drawer || root.answer !== "")
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 53 }
    height: root.drawer ? parent.height - 122 : 34
    Behavior on height { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    lit: true; fill: "#ff121617"; clip: true
    title: "DIAGNOSIS" + (root.sending ? " // RECEIVING" : root.trouble ? " // FAILED" : "")
    Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: root.drawer ? "[ HIDE ]" : "[ OPEN ]"; color: Theme.amber; MouseArea { anchors { fill: parent; margins: -10 } onClicked: root.drawer = !root.drawer } }
    Flickable {
      anchors { fill: parent; margins: 10; topMargin: 34; bottomMargin: acts.visible ? 96 : 10 } contentHeight: reply.height; clip: true; boundsBehavior: Flickable.StopAtBounds
      Column {
        id: reply
        width: parent.width; spacing: 9
        Txt { visible: root.trouble !== ""; width: parent.width; wrapMode: Text.Wrap; color: Theme.alarm; text: "Not sent or not finished: " + root.trouble }
        Txt { width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13; lineHeight: 1.3; text: root.plain || (root.sending ? "Waiting for the model..." : "") }
      }
    }
    Item { // always in sight, however long the answer is
      id: acts
      readonly property bool calm: root.verdict === "no"
      visible: root.drawer && root.answer !== "" && !root.sending
      anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 } height: 80
      Row {
        spacing: 8
        Key { width: acts.width * 0.62 - 8; height: 46; primary: true; label: acts.calm ? "[ CLOSE THIS CASE ]" : "[ FIX IT FOR ME ]"; onTapped: acts.calm ? root.finish() : root.fix() }
        Key { width: acts.width * 0.38; height: 46; label: acts.calm ? "[ ASK AGENT ]" : "[ MARK DONE ]"; onTapped: acts.calm ? root.fix() : root.finish() }
      }
      Txt { y: 52; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; color: root.busy ? Theme.amber : Theme.mist; font.pixelSize: 10
        text: root.busy ? root.busy : acts.calm ? "Nothing needs fixing." : "Your agent does the work and closes the case when it is solved. Administrator steps need your password." }
    }
  }
}
