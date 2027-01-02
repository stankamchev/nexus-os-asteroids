import QtQuick
import Quickshell.Io

// What the agent screen shows, and the way of an order: first nexus-do, which does
// simple things by itself. What it does not know goes to the AI agent in its terminal.
Item {
  id: root
  property bool live: false // the screen is open
  property var notes: []
  property string phase: "ready" // working, answer, error, ask
  property string order: ""
  property string say: ""
  property string token: ""
  property string hint: ""
  property alias input: prompt.input
  readonly property bool thinking: phase === "working" || (live && !Sys.listening && Sys.voiceBusy)
  readonly property string header: "AGENT // " + (Sys.listening ? "LISTENING" : thinking ? "THINKING" : "READY")
  readonly property bool noAgent: Sys.agentKnown && Sys.agent === ""
  signal leave()

  onLiveChanged: {
    calm(); hint = ""
    if (phase !== "working") phase = "ready" // leaving a question is a no
    if (live) { input.forceActiveFocus(); if (Sys.listening) listen() }
  }
  function toAgent(t) { if (Sys.listening) Sys.toggleVoice(); phase = "ready"; leave(); Sys.ask(t) }
  function submit(t) {
    t = t.replace(/^[\s-]+/, "").trim() // a leading dash would be an option of nexus-do
    if (t === "" || phase === "working") return
    if (Sys.listening) Sys.toggleVoice()
    calm(); order = t; hint = ""
    if (Sys.canDo) start([t]); else toAgent(t)
  }
  function start(args) {
    if (doer.running) { phase = "error"; say = "The order before this one is still running."; return }
    phase = "working"; doer.command = ["nexus-do"].concat(args); doer.started = false; doer.running = true
    late.restart()
  }
  function approve() { if (phase === "ask" && !early.running) start(["--approve", token]) }
  function refuse() { if (!early.running) { phase = "answer"; say = "Not done." } }
  function result(line) {
    if (phase !== "working") return
    late.stop()
    let r = null; try { r = JSON.parse(line) } catch (e) {}
    const text = r && r.say ? String(r.say) : ""
    if (r && r.kind === "agent") { if (live) toAgent(String(r.text || order)); else phase = "ready"; return }
    if (!live) { phase = "ready"; return } // the screen was left: nobody to ask or tell
    if (r && r.kind === "ask" && r.token) { token = String(r.token); say = text || "Do this?"; phase = "ask"; input.focus = false; early.restart(); expiry.restart() }
    else if (r && r.kind === "done") { say = text || "Done."; phase = "answer" }
    else { say = text || "That did not work."; phase = "error" }
  }
  Process {
    id: doer
    property bool started: false
    stdout: SplitParser { onRead: l => { if (l.trim()) root.result(l) } }
    onStarted: started = true
    onRunningChanged: if (!running) Qt.callLater(() => {
      if (doer.running || root.phase !== "working") return
      late.stop()
      if (doer.started || doer.command[1] === "--approve") root.result(""); else root.toAgent(root.order)
    })
  }
  property int patience: 50000 // mobile data and the hotspot take their time
  Timer { id: late; interval: root.patience; onTriggered: { root.phase = "error"; root.say = "No answer, it takes too long. It may still have been done: look before you ask again."; doer.signal(9) } }
  Timer { id: expiry; interval: 120000; onTriggered: if (root.phase === "ask") { root.phase = "answer"; root.say = "The question ran out after 2 minutes. Nothing was done." } }
  // The buttons come up where a finger may just be tapping.
  Timer { id: early; interval: 500 }

  // Spoken words are typed into the field by voxtype. They are sent by themselves once
  // it has finished and nothing more comes; typing by hand still needs Enter.
  property bool heard: false
  property string before: ""
  readonly property bool counting: count.running
  property real rest: 0
  function listen() { calm(); heard = true; before = input.text; hint = "" }
  function calm() { heard = false; quiet.stop(); nothing.stop(); count.stop() }
  function voice() {
    if (!live) return
    if (Sys.listening) { if (!heard || nothing.running) listen(); return }
    if (!heard || counting) return
    quiet.stop(); nothing.stop()
    if (!Sys.voiceBusy) { nothing.restart(); if (input.text !== before) quiet.restart() }
  }
  Connections {
    target: Sys
    enabled: root.live
    function onVoiceChanged() { root.voice() }
    function onVoiceBusyChanged() { root.voice() }
    function onListeningChanged() { if (Sys.listening) { if (root.phase !== "working") root.phase = "ready"; root.listen() } else root.voice() }
  }
  Connections {
    target: root.input
    enabled: root.heard
    function onTextChanged() { if (root.counting) { root.calm(); root.hint = "Not sent. Enter sends it." } else if (!Sys.listening) quiet.restart() }
  }
  Timer { id: quiet; interval: 700; onTriggered: if (Sys.voice !== "" && !Sys.voiceBusy && root.input.text.trim() !== "" && root.input.text !== root.before && root.phase !== "working") { nothing.stop(); count.restart() } }
  Timer { id: nothing; interval: 1500; onTriggered: { if (root.input.text === root.before) { root.calm(); root.hint = "I heard no words. Try again." } } }
  NumberAnimation { id: count; target: root; property: "rest"; from: 1; to: 0; duration: 2000; onFinished: { const t = root.input.text; root.input.clear(); root.submit(t) } }

  Image { anchors { top: parent.top; topMargin: -44; left: parent.left; right: parent.right } height: 897; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
  Rectangle { anchors.fill: parent; color: "#8C14100C" }
  Loader { id: mic; active: root.live && Sys.listening && Sys.screenOn; source: "MicLevel.qml" }
  Ring {
    readonly property real room: bottomPart.y - 40
    anchors.horizontalCenter: parent.horizontalCenter; y: 20
    width: Math.max(0, Math.min(330, room)); height: width; visible: room > 130
    wave: true; live: root.live && Sys.screenOn && (Sys.listening || root.thinking)
    level: mic.item ? mic.item.level : -1
    MouseArea { objectName: "ring"; anchors.fill: parent; onClicked: { root.input.forceActiveFocus(); Sys.toggleVoice() } }
  }
  component Card: Frame {
    id: face
    property alias title: t.text
    property alias info: s.text
    signal tapped()
    height: 92; fill: area.pressed ? Theme.dim : Theme.glass
    Label { id: t; x: 17; y: 13; font.pixelSize: 14; color: Theme.amber }
    Label { id: s; x: 17; y: 36; width: parent.width - 30; font.pixelSize: 14; wrapMode: Text.Wrap; maximumLineCount: 2 }
    MouseArea { id: area; anchors.fill: parent; onClicked: face.tapped() }
  }
  Column {
    id: bottomPart
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 11 }
    spacing: 18
    Item {
      width: parent.width; height: talk.height
      // Words over the wallpaper need something dark behind them.
      Rectangle { anchors { fill: parent; topMargin: -12; bottomMargin: -10 } visible: root.phase !== "ready" && root.phase !== "ask" || root.input.text !== "" || Sys.listening || root.thinking || root.hint !== ""; radius: 8; color: "#B3100E0C" }
      Column {
        id: talk
        x: 16; width: parent.width - 32; spacing: 10
        Label {
          objectName: "words"
          readonly property string typed: root.input.text
          readonly property bool sent: root.phase !== "ready" && typed === "" && !Sys.listening
          width: parent.width; font.pixelSize: sent ? 14 : 17; color: sent ? Theme.amber : Theme.text
          wrapMode: Text.Wrap; maximumLineCount: sent ? 2 : 4; textFormat: Text.PlainText
          text: "> " + (Sys.listening ? (Sys.sw.mic === "off" ? "The microphone is switched off." : "I am listening. Tap the ring when you are done.")
            : typed ? typed : sent ? root.order : root.thinking ? "Writing down what you said..." : root.hint || "Ready. Awaiting directive.")
        }
        Label {
          objectName: "answer"
          visible: !Sys.listening && ["working", "answer", "error"].includes(root.phase)
          width: parent.width; font.pixelSize: 18; wrapMode: Text.Wrap; textFormat: Text.PlainText
          maximumLineCount: Math.max(3, Math.min(10, Math.floor((root.height - 290) / 24)))
          color: root.phase === "error" ? Theme.warn : Theme.text
          text: root.phase === "working" ? "Working on it..." : root.say
        }
        Label { visible: root.hint !== "" && root.input.text !== ""; text: root.hint; font.pixelSize: 12; color: Theme.amber }
        Item {
          visible: root.counting; width: parent.width; height: 26
          Label { text: "SENDING // TOUCH TO STOP"; font.pixelSize: 12; color: Theme.amber }
          Rectangle { y: 21; width: parent.width; height: 4; radius: 2; color: "#66504840" }
          Rectangle { y: 21; width: parent.width * root.rest; height: 4; radius: 2; color: Theme.amber }
        }
      }
    }
    Frame {
      visible: root.phase === "ask"
      width: parent.width; height: question.height + 104
      fill: Theme.sheet
      Label { id: question; objectName: "question"; x: 18; y: 18; width: parent.width - 36; font.pixelSize: 18; wrapMode: Text.Wrap; maximumLineCount: 6; textFormat: Text.PlainText; text: root.say }
      Row {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 16 } spacing: 12
        Button { objectName: "approve"; width: (parent.width - 12) / 2; height: 54; size: 15; on: true; text: "[APPROVE]"; onClicked: root.approve() }
        Button { objectName: "no"; width: (parent.width - 12) / 2; height: 54; size: 15; text: "[NO]"; onClicked: root.refuse() }
      }
    }
    Row {
      visible: root.phase !== "ask" && !root.noAgent
      width: parent.width; spacing: 11
      Repeater {
        model: [["[BRIEF]", root.notes.length + " unread\nnotifications", "Give me a short brief of this phone: failed services, battery, storage and pending package updates. Only read, change nothing."],
                ["[SYS]", Sys.failed + " errors\n" + Sys.temp + "\u00b0C", "Check this phone's failed services and recent errors and explain them. Only read, change nothing."]]
        Card { required property var modelData; width: (parent.width - 11) / 2; objectName: modelData[0]; title: modelData[0]; info: modelData[1]; onTapped: root.toAgent(modelData[2]) }
      }
    }
    Card { objectName: "setup"; visible: root.phase !== "ask" && root.noAgent; width: parent.width; title: "[SET UP AN AI AGENT]"; info: "Simple orders work without one. Anything more needs it."; onTapped: root.toAgent("") }
    Prompt { id: prompt; width: parent.width; height: 46; busy: root.phase === "working"; onSubmitted: t => root.submit(t); onVoice: { input.forceActiveFocus(); Sys.toggleVoice() } onTerminal: root.toAgent("") }
  }
  MouseArea { objectName: "halt"; anchors.fill: parent; enabled: root.counting; visible: enabled; onPressed: { root.calm(); root.hint = "Not sent. Enter sends it." } }
}
