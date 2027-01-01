import QtQuick
import Quickshell
import Quickshell.Io

Item {
  id: root
  property bool live: false
  property int want: 0
  property var cases: []
  property var c: null
  property string note: ""
  property string answer: ""
  property string trouble: ""
  property bool offline: false
  property bool sending: false
  property int asked: 0
  property bool drawer: false
  readonly property int pos: c ? cases.findIndex(x => x.case === c.case) : -1
  readonly property bool done: c !== null && c.status !== "OPEN"
  function pad(n) { return String(n).padStart(3, "0") }
  function show(n) {
    Link.ask("get_case", n ? { case: n } : {}, (x, e) => {
      if (!x) { if (e !== "no open case") root.note = e; else if (!n) root.c = null; return }
      if (!root.c || root.c.case !== x.case) { if (!root.sending) { root.answer = ""; root.trouble = ""; root.offline = false; root.drawer = false }; root.offering = false }
      root.c = x
      if (!root.sending) saved.reload()
    })
  }
  function load() { Link.ask("list_cases", { limit: 100 }, x => { if (x) root.cases = x }); show(want) }
  onLiveChanged: if (live) load()
  onWantChanged: if (live) load()
  Connections {
    target: Link
    function onSnapChanged() { if (root.live) { Link.ask("list_cases", { limit: 100 }, x => { if (x) root.cases = x }); if (root.c) root.show(root.c.case) } }
  }
  function finish(method, extra) { Link.ask(method, Object.assign({ case: c.case }, extra), (x, e) => { if (e) root.note = e; else { root.want = 0; root.c = null; root.load() } }) }
  readonly property var rep: c && c.repair ? c.repair : null
  readonly property bool undoable: rep !== null && rep.state === "done" && rep.files.length + rep.packages.length > 0
  function fixNow(n) { Link.ask("get_case", { case: n }, x => { if (x) { root.c = x; root.fix() } }) }
  property bool offering: false // a known repair is shown, and waits for a yes
  property var before: null     // the case it comes from
  function fix(fresh) {
    if (mend.running) return
    if (canRepeat && !fresh) { before = null; offering = true; Link.ask("get_case", { case: known.case }, x => root.before = x); return }
    offering = false
    trouble = ""; offline = false; note = ""; asked = c.case
    mend.command = ["faultguard", "fix", String(c.case), "--json", "--new"]; mend.running = true
  }
  readonly property var known: c && c.known ? c.known : null
  readonly property bool canRepeat: known !== null && known.repeat && !done
  function repeat() { root.offering = false; root.note = "Repairing. Then I watch for a minute if it holds."; Quickshell.execDetached(["faultguard", "repeat", String(c.case)]) }
  Process { // the agent opens in its own window
    id: mend
    stdout: SplitParser { onRead: line => { try { const m = JSON.parse(line); if (m.event === "offline") { root.offline = true; root.trouble = m.text; root.drawer = true } else if (m.event === "busy") { root.note = m.text; root.drawer = false } } catch (e) { } } }
    stderr: SplitParser { onRead: line => root.note = line }
  }
  function transmit() {
    if (sending) return
    answer = ""; trouble = ""; offline = false; sending = true; drawer = true; asked = c.case
    send.command = ["faultguard", "dispatch", String(c.case)]
    send.running = true
  }
  readonly property string verdict: { const m = answer.match(/^\W*FIX:\W*(yes|no)\W*$/im); return m ? m[1].toLowerCase() : "" }
  readonly property string plain: answer.replace(/^\W*FIX:.*$/gim, "").replace(/\*\*|^#+ /gm, "").trim()
  FileView { // an answer that came earlier is still there
    id: saved
    path: root.c ? (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/faultguard/answers/answer-" + root.pad(root.c.case) + ".md" : ""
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
        else if (m.event === "offline") { root.offline = true; root.trouble = m.text }
        else if (m.event === "handoff") root.drawer = false // the agent opens by itself
      }
    }
    onExited: code => { root.sending = false; if (code && !root.trouble) root.trouble = "sending failed" }
  }

  Panel {
    visible: root.c === null
    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
    height: 128; title: "INCIDENTS // NONE OPEN"
    Txt { x: 12; y: 40; width: parent.width - 24; wrapMode: Text.Wrap; elide: Text.ElideNone; lineHeight: 1.3; text: root.note || "No program has crashed and no service has failed. Finished cases are in PATCH_LOG." }
  }
  Column {
    id: page
    visible: root.c !== null
    anchors.fill: parent; spacing: 7
    Panel {
      width: parent.width; height: 64; lit: !root.done
      Head { x: 12; y: 8; width: parent.width - 180; text: root.c ? "INCIDENT #" + root.pad(root.c.case) : ""; font.pixelSize: 18; color: Theme.amber }
      Rectangle { x: 150; y: 11; width: badge.width + 12; height: 19; color: "transparent"; border.width: 1; border.color: root.done ? Theme.mist : Theme.alarm
        Head { id: badge; anchors.centerIn: parent; text: !root.c ? "" : root.done ? "DONE" : root.c.code.toUpperCase(); font.pixelSize: 12; color: root.done ? Theme.mist : Theme.alarm } }
      Txt { x: 12; y: 38; width: parent.width - 110; color: Theme.mist; font.pixelSize: 10
        text: !root.c ? "" : (root.c.android ? "LAYER: WAYDROID" : root.c.package && root.c.package.name ? root.c.package.name + " " + root.c.package.version : "LAYER: " + root.c.layer) + " \u00b7 " + Qt.formatDateTime(new Date(root.c.last * 1000), "dd MMM hh:mm") + (root.c.count > 1 ? " \u00b7 \u00d7" + root.c.count : "") }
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
      width: parent.width; height: 150; title: root.c ? root.c.title.toUpperCase() : ""
      Txt { x: 12; y: 33; width: parent.width - 24; wrapMode: Text.Wrap; maximumLineCount: 3; text: root.c ? root.note || root.c.why.replace("Undo that repair? ", "") : "" }
      Chain { x: 12; y: 72; width: parent.width - 24; height: 66; c: root.c }
    }
    Panel {
      width: parent.width; height: page.height - y - (takeback.visible ? 159 : 106); title: "TRACE & EVIDENCE"
      Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: "[ OPEN REPORT ]"; color: Theme.amber
        MouseArea { anchors { fill: parent; margins: -10 } onClicked: Quickshell.execDetached(["xdg-open", Quickshell.env("HOME") + "/Documents/FaultGuard/reports/" + root.c.report]) } }
      Rectangle {
        anchors { fill: parent; margins: 8; topMargin: 33 } color: "#ff0e1112"; border.width: 1; border.color: "#90000000"
        Flickable {
          anchors { fill: parent; margins: 7 } contentHeight: trace.height; clip: true; boundsBehavior: Flickable.StopAtBounds
          Txt {
            id: trace
            width: parent.width; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone; font.pixelSize: 9; lineHeight: 1.25
            text: {
              const c = root.c; if (!c) return ""
              const p = c.package || {}, out = []
              if (p.name) out.push("PACKAGE  " + p.name + " " + p.version, "FILES    " + (p.altered.length ? p.altered.length + " differ from the package" : "intact"), "LIBS     " + (p.missing.length ? "missing " + p.missing.join(", ") : "all found"), "")
              if (c.known) {
                out.push("LEARNED  " + (c.known.exact ? "same" : "similar") + " fault, case #" + root.pad(c.known.case) + ": " + c.known.note, "         lasted " + c.known.good + "x, came back within a day " + c.known.bad + "x")
                for (const k of c.known.commands) out.push("         ran: " + k)
                out.push("")
              }
              if (c.repair && c.repair.files) {
                const r = c.repair
                out.push("REPAIR   " + ({ running: "your agent is at work", done: "done, can be undone", undone: "undone" })[r.state])
                for (const f of r.files) out.push(f.what.padEnd(8) + " " + f.path, ...f.diff.map(x => "  " + x))
                for (const k of r.packages) out.push("package  " + k[0] + " " + (k[1] || "not installed") + " -> " + (k[2] || "removed"))
                for (const k of r.failed) out.push("NOT UNDONE  " + k[0] + ": " + k[1])
                out.push("")
              }
              if (c.text.length) out.push("RECORDED", ...c.text, "")
              if (c.log.length) out.push("LOG", ...c.log, "")
              if (p.history && p.history.length) out.push("LAST PACKAGE CHANGES", ...p.history)
              return out.join("\n")
            }
          }
        }
      }
    }
    Key { // it may come from a repair
      id: takeback
      objectName: "takeback"
      property int asked: 0 // the case whose repair was just taken back
      readonly property var a: root.c && !root.done && root.c.after ? root.c.after : null
      property bool sure: false
      visible: a !== null; on: a !== null && !a.undone && asked !== a.case; width: parent.width; height: 46
      label: a === null ? "" : a.undone ? "THAT REPAIR WAS UNDONE" : asked === a.case ? "PUTTING IT BACK..." : sure ? "[ SURE? PUT IT BACK ]" : "[ UNDO THE REPAIR OF " + (a.who === "PERF_GUARD" ? "PERF" : "FAULT") + " CASE #" + root.pad(a.case) + " ]"
      onTapped: if (sure) { sure = false; asked = a.case; Quickshell.execDetached([a.who === "PERF_GUARD" ? "perfguard" : "faultguard", "undo", String(a.case)]); wait.left = 90; wait.restart() } else { sure = true; letgo.restart() }
      Timer { id: letgo; interval: 4000; onTriggered: takeback.sure = false }
      Timer { // look until it is done; after three minutes it was refused
        id: wait
        property int left: 0
        interval: 2000; repeat: true
        onTriggered: { if (--left <= 0 || takeback.a === null || takeback.a.undone) { stop(); takeback.asked = 0 } else root.show(root.c.case) }
      }
    }
    Row {
      width: parent.width; height: 46; spacing: 8
      Slide { width: parent.width - 96; height: 46; busy: root.sending; label: root.offline ? ">>> TRY AGAIN (SLIDE)" : ">>> ONLY EXPLAIN IT (SLIDE)"; onSent: root.transmit() }
      Key {
        id: copy
        property bool done: false
        width: 88; height: 46; label: done ? "COPIED" : "[ COPY ]"
        onTapped: { Quickshell.execDetached(["wl-copy", "--", root.c.prompt]); done = true; back.restart() }
        Timer { id: back; interval: 1500; onTriggered: copy.done = false }
      }
    }
    Row {
      width: parent.width; height: 46; spacing: 8
      visible: !root.done
      Key { width: parent.width - 212; height: 46; primary: true; label: root.verdict === "no" ? "[ CHECK & FIX ]" : "[ FIX IT FOR ME ]"; onTapped: root.fix() }
      Key { width: 98; height: 46; label: "[ DONE ]"; onTapped: root.finish("close_case", { force: true, note: "Closed by hand." }) }
      Key { width: 98; height: 46; label: sure ? "NEVER TELL?" : "[ HARMLESS ]"
        property bool sure: false
        onTapped: if (sure) { sure = false; root.finish("set_harmless", {}) } else { sure = true; calm.restart() }
        Timer { id: calm; interval: 4000; onTriggered: parent.sure = false } }
    }
    Key {
      id: back2
      property bool sure: false
      visible: root.done; on: root.undoable; width: parent.width; height: 46
      label: !root.undoable ? (root.rep && root.rep.state === "undone" ? "THE REPAIR WAS UNDONE" : "NOTHING TO UNDO") : sure ? "[ SURE? PUT EVERYTHING BACK ]" : "[ UNDO THE REPAIR ]"
      onTapped: if (sure) { sure = false; Quickshell.execDetached(["faultguard", "undo", String(root.c.case)]) } else { sure = true; hold.restart() }
      Timer { id: hold; interval: 4000; onTriggered: back2.sure = false }
    }
  }
  Panel { // the known repair: nobody has to remember what it was
    visible: root.offering && root.canRepeat
    anchors { fill: parent; topMargin: 71 }
    z: 2; lit: true; fill: "#ff121617"; title: "I KNOW THIS FAULT"
    MouseArea { anchors.fill: parent } // nothing behind it can be pressed
    Flickable {
      anchors { fill: parent; margins: 12; topMargin: 38; bottomMargin: 122 } contentHeight: told.height; clip: true; boundsBehavior: Flickable.StopAtBounds
      Column {
        id: told
        width: parent.width; spacing: 6
        readonly property var k: root.known || ({ note: "", changed: [], commands: [], case: 0 })
        readonly property var lines: root.before && root.before.repair ? [].concat(...root.before.repair.files.map(f => [f.path.split("/").pop() + (f.what === "new" ? " (new file)" : f.what === "removed" ? " (removed)" : "")].concat(f.diff.filter(x => /^[-+]/.test(x)).slice(0, 8)))) : k.changed
        Head { topPadding: 8; color: Theme.amber; font.pixelSize: 12; text: "IT HAPPENED BEFORE" }
        Txt { width: told.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13; lineHeight: 1.25; text: (root.before ? Qt.formatDateTime(new Date(root.before.first * 1000), "d MMMM yyyy, hh:mm") + ", " : "") + "case #" + root.pad(told.k.case) + "." }
        Head { topPadding: 8; color: Theme.amber; font.pixelSize: 12; text: "WHAT FIXED IT" }
        Txt { width: told.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13; lineHeight: 1.25; text: told.k.note }
        Head { topPadding: 8; color: Theme.amber; font.pixelSize: 12; visible: told.lines.length > 0; text: "WHAT I WILL CHANGE" }
        Repeater {
          model: told.lines
          Txt { required property string modelData; width: told.width; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone; font.pixelSize: 11; lineHeight: 1.25; text: modelData.replace(/^-/, "old:  ").replace(/^\+/, "new:  "); color: modelData[0] === "+" ? Theme.amber : modelData[0] === "-" ? Theme.mist : Theme.gold }
        }
        Head { topPadding: 8; color: Theme.amber; font.pixelSize: 12; text: "GOOD TO KNOW" }
        Txt { width: told.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13; lineHeight: 1.25; text: (told.k.commands.length ? "I ask for your password, because this is a system setting. " : "") + "A copy is made first, so you can undo it. Then I watch for a minute if it holds." }
      }
    }
    Key { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10; bottomMargin: 62 } height: 46; primary: true; label: "[ YES, DO THIS REPAIR ]"; onTapped: root.repeat() }
    Row {
      anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 } height: 44; spacing: 8
      Key { width: (parent.width - 8) / 2; height: 44; label: "[ ASK THE AI ]"; onTapped: root.fix(true) }
      Key { width: (parent.width - 8) / 2; height: 44; label: "[ NOT NOW ]"; onTapped: root.offering = false }
    }
  }
  Panel { // the model's answer
    visible: root.c !== null && (root.drawer || root.answer !== "")
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 106 }
    height: root.drawer ? parent.height - 177 : 34
    Behavior on height { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    lit: true; fill: "#ff121617"; clip: true
    title: "DIAGNOSIS" + (root.sending ? " // RECEIVING" : root.offline ? " // OFFLINE" : root.trouble ? " // FAILED" : root.verdict === "no" ? " // NOTHING TO FIX" : root.verdict === "yes" ? " // NEEDS FIXING" : "")
    Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: root.drawer ? "[ HIDE ]" : "[ OPEN ]"; color: Theme.amber; MouseArea { anchors { fill: parent; margins: -10 } onClicked: root.drawer = !root.drawer } }
    Flickable {
      anchors { fill: parent; margins: 10; topMargin: 34 } contentHeight: reply.height; clip: true; boundsBehavior: Flickable.StopAtBounds
      Column {
        id: reply
        width: parent.width; spacing: 9
        Txt { visible: root.trouble !== ""; width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone; color: root.offline ? Theme.amber : Theme.alarm; text: root.offline ? root.trouble + "\n\nYou find it under Documents / FaultGuard / reports:\n" + (root.c ? root.c.report : "") : "Not sent or not finished: " + root.trouble }
        Txt { width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13; lineHeight: 1.3; text: root.plain || (root.sending ? "Waiting for the model..." : "") }
      }
    }
  }
}
