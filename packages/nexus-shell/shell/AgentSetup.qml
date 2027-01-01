import QtQuick
import Quickshell.Io

// The coding agents: get one, sign in, make it the active one.
Item {
  id: root
  property bool live: false
  property var states: ({}) // as nexus-agent --list reports them
  property string active: ""
  property string busy: ""
  property string line: ""  // the last thing the installer said
  property string problem: ""
  readonly property string note: problem !== "" ? problem : busy !== "" ? "GETTING " + agents.find(a => a.id === busy).name + "..."
    : active !== "" ? "ACTIVE // " + agents.find(a => a.id === active).name : "NO ACTIVE AGENT // CHOOSE ONE"
  readonly property var agents: [
    { id: "claude", name: "CLAUDE CODE", by: "ANTHROPIC" }, { id: "agy", name: "ANTIGRAVITY", by: "GOOGLE" },
    { id: "codex", name: "CODEX", by: "OPENAI" }, { id: "opencode", name: "OPENCODE", by: "MANY MODELS" }
  ]
  signal leave() // a terminal is coming, make room
  function check() { if (!Sys.demo) lister.running = true }
  function install(id, latest) {
    if (busy !== "" || Sys.demo) return
    busy = id; line = problem = ""
    getter.command = ["nexus-agent", "--install", id].concat(latest ? ["latest"] : [])
    getter.running = true
  }
  function use(id) { if (chooser.running) return; chooser.command = ["nexus-agent", "--use", id]; chooser.running = true }
  function step(id) { // how many of the three steps are done
    const s = states[id]
    return s === "ready" || s === "unchecked" ? (active === id ? 3 : 2) : s === "signedout" ? 1 : 0
  }
  function act(id) {
    const s = states[id]
    if (s === "missing" || s === "asleep") install(id, false)
    else if (s === "signedout") { leave(); Sys.run(["nexus-agent", "--login", id]) }
    else if (active === id) { leave(); Sys.ask("") }
    else if (s) use(id)
  }
  onLiveChanged: if (live) { problem = ""; check() }

  Process {
    id: lister
    command: ["nexus-agent", "--list"]
    stdout: SplitParser {
      onRead: l => {
        const i = l.indexOf("="), k = l.slice(0, i), v = l.slice(i + 1)
        if (k === "active") { root.active = v; Sys.agent = v; Sys.agentKnown = true }
        else root.states = Object.assign({}, root.states, { [k]: v })
      }
    }
  }
  Process {
    id: getter
    stdout: SplitParser { onRead: l => { const t = l.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, "").trim(); if (t) root.line = t } }
    onExited: code => { root.problem = code ? "FAILED // " + (root.line || "NO REASON GIVEN") : ""; root.busy = ""; root.check() }
  }
  Process { id: chooser; onExited: code => { root.problem = code ? "COULD NOT SWITCH" : ""; root.check() } }

  Flickable {
    anchors.fill: parent; clip: true; contentHeight: all.height; boundsBehavior: Flickable.StopAtBounds
    Column {
      id: all
      width: parent.width; spacing: 9
      Repeater {
        model: root.agents
        Rectangle {
          id: card
          required property var modelData
          readonly property string state1: root.states[modelData.id] || ""
          readonly property bool on: root.active === modelData.id
          readonly property bool getting: root.busy === modelData.id
          width: all.width; height: 112; radius: 6
          color: on ? "#59805A28" : "#40303030"
          border { width: on ? 1.5 : 1; color: on ? Theme.amber : "#44907040" }
          Icon { x: 14; y: 16; code: 0xF06A9; opacity: card.on ? 1 : 0.65 }
          Label { x: 50; y: 10; text: modelData.name; font.pixelSize: 15; color: card.on ? Theme.amber : Theme.text }
          Label { x: 50; y: 32; width: parent.width - 64; font.pixelSize: 11; opacity: 0.7; textFormat: Text.PlainText
            text: card.getting ? (root.line || "WAITING FOR THE INSTALLER") : modelData.by + " // " + ({
              missing: "NOT INSTALLED", asleep: "DOWNLOADED, NOT SWITCHED ON", signedout: "NOT SIGNED IN",
              unchecked: "NO INTERNET TO CHECK", ready: card.on ? "SIGNED IN, ANSWERS YOU" : "SIGNED IN" }[card.state1] || "CHECKING...") }
          Row { // get, sign in, active
            x: 50; y: 72; spacing: 5
            Repeater { model: 3; Rectangle { required property int index; width: 20; height: 4; radius: 2; color: index < root.step(modelData.id) ? Theme.amber : Theme.dim } }
          }
          Row {
            anchors { right: parent.right; rightMargin: 10; bottom: parent.bottom; bottomMargin: 10 } spacing: 8
            Button { width: 76; height: 42; size: 11; text: "UPDATE"; visible: root.step(modelData.id) > 0 && root.busy === ""; onClicked: root.install(modelData.id, true) }
            Button {
              width: 112; height: 42; size: 12; on: card.state1 !== "" && !card.getting
              opacity: root.busy !== "" && !card.getting ? 0.4 : 1
              text: card.getting ? "..." : ({ missing: "INSTALL", asleep: "SWITCH ON", signedout: "SIGN IN" })[card.state1] || (card.state1 === "" ? "..." : card.on ? "OPEN" : "SET ACTIVE")
              onClicked: if (root.busy === "") root.act(modelData.id)
            }
          }
        }
      }
      Label { width: parent.width; wrapMode: Text.Wrap; opacity: 0.65; font.pixelSize: 11
        text: "The active agent answers the search bar, BRIEF ME, APPLY PATCH and RUN AUDIT. Each agent keeps its own permission prompts." }
    }
  }
}
