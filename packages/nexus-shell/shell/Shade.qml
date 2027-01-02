import QtQuick
import Quickshell
import Quickshell.Wayland

// Quick settings and notifications. Follows the finger down from the top bar.
PanelWindow {
  id: root
  property bool open: false
  property var notes: []
  property var arrived: ({}) // notification number -> when it came
  property var time
  property real pull: 0
  property int page: pages.currentIndex
  readonly property bool wide: width > height
  readonly property int columns: wide ? 6 : 3
  readonly property int rows: wide ? 2 : 3
  readonly property int perPage: columns * rows
  signal detail(string page)
  signal agent()
  signal power()
  signal lock()
  function dragTo(p) { slide.stop(); pull = Math.max(0, Math.min(1, p)) }
  function settle(o) { if (open === o) { slide.to = o ? 1 : 0; slide.restart() } else open = o }
  function ago(at) {
    const min = open && time ? Math.max(0, Math.floor((Date.now() - at) / 60000)) : 0 // open and time: asked again when they change
    if (!at || min < 1) return "now"
    if (min < 60) return min + " min ago"
    if (min < 1440) return Math.floor(min / 60) + " h ago"
    return min < 2880 ? "1 day ago" : Math.floor(min / 1440) + " days ago"
  }
  function showPage(i) { pages.currentIndex = i }
  onOpenChanged: { slide.to = open ? 1 : 0; slide.restart(); if (open) Sys.refresh(); else pages.currentIndex = 0 }
  NumberAnimation { id: slide; target: root; property: "pull"; duration: 190; easing.type: Easing.OutCubic }

  visible: pull > 0
  color: "transparent"
  anchors { top: true; bottom: true; left: true; right: true }
  exclusionMode: ExclusionMode.Ignore
  WlrLayershell.namespace: "nexus-shade"
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

  readonly property var tiles: [
    ["wifi", "WI-FI", 0xF05A9], ["data", "MOBILE DATA", 0xF04A2], ["bluetooth", "BLUETOOTH", 0xF00AF],
    ["hotspot", "HOTSPOT", 0xF0003], ["airplane", "AIRPLANE", 0xF001D], ["location", "LOCATION", 0xF034E],
    ["sound", "SOUND", 0xF057E], ["dnd", "DO NOT DISTURB", 0xF0376], ["torch", "TORCH", 0xF0244],
    ["rotate", "AUTO-ROTATE", 0xF0475], ["saver", "BATTERY SAVER", 0xF032A], ["night", "NIGHT LIGHT", 0xF0594],
    ["mic", "MICROPHONE", 0xF036C], ["nfc", "NFC", 0xF0396], ["screenshot", "SCREENSHOT", 0xF0A35],
    ["record", "SCREEN REC", 0xF044B], ["dark", "DARK APPS", 0xF050E], ["awake", "STAY AWAKE", 0xF0176],
    ["timeout", "SCREEN TIMEOUT", 0xF051B], ["keyboard", "KEYBOARD", 0xF030C], ["lang", "LANGUAGE", 0xF05CA],
    ["glyph", "GLYPH LIGHTS", 0xF0335], ["voice", "VOICE", 0xF05CB], ["agent", "AGENT", 0xF303]
  ]
  function isOn(k) { return k === "voice" ? Sys.listening : k === "agent" ? Sys.agent !== "" : Sys.sw[k] === "on" }
  function sub(k) {
    if (Sys.waiting[k]) return "..."
    if (k === "wifi" && Sys.wifi) return Sys.wifiName || "ON"
    if (k === "data" && Sys.data) return (Sys.carrier || "ON").toUpperCase()
    if (k === "voice") return Sys.listening ? "LISTENING" : Sys.voice ? "STANDBY" : "OFF"
    if (k === "agent") return Sys.agent === "agy" ? "ANTIGRAVITY" : Sys.agent.toUpperCase() || (Sys.canDo ? "NO AI YET" : "SET UP")
    if (k === "lang") return (Sys.sw.lang || "us").toUpperCase()
    if (k === "timeout") return Sys.timeout < 60 ? Sys.timeout + " SEC" : Sys.timeout / 60 + " MIN"
    if (k === "keyboard") return "SHOW / HIDE"
    if (k === "screenshot") return "TAKE ONE"
    if (k === "dnd" && isOn(k)) return "CALLS RING"
    if (k === "sound") return isOn(k) ? "ON" : "MUTED"
    return isOn(k) ? "ON" : "OFF"
  }
  function tap(k) {
    if (k === "voice") Sys.toggleVoice()
    else if (k === "agent") agent()
    else if (k === "keyboard") { open = false; Sys.run(["nexus-osk", "toggle"]) }
    else if (k === "lang") Sys.run(["nexus-osk", "next"])
    else if (k === "timeout") Sys.nextTimeout()
    else if (k === "screenshot") { open = false; Sys.screenshot() }
    else { if (k === "record" && !isOn(k)) open = false; Sys.flip(k) }
  }
  readonly property var deep: ["wifi", "bluetooth", "hotspot", "agent"] // tiles with a page behind them
  function hold(k) { if (deep.includes(k)) detail(k) }

  Rectangle { anchors.fill: parent; color: "#A6100E0C"; opacity: root.pull }
  MouseArea { anchors.fill: parent; onClicked: root.open = false }
  Item {
    id: sheet
    width: parent.width; height: parent.height; y: (root.pull - 1) * height
    DragHandler {
      target: null; xAxis.enabled: false
      grabPermissions: PointerHandler.CanTakeOverFromAnything
      onActiveTranslationChanged: if (active) root.dragTo(1 + activeTranslation.y / 520)
      onActiveChanged: if (!active) root.settle(root.pull > 0.85)
    }
    Frame {
      id: controls
      anchors { top: parent.top; topMargin: root.wide ? 8 : 48; left: parent.left; right: parent.right; leftMargin: 11; rightMargin: 11 }
      height: pages.y + pages.height + 26 + (root.wide ? 66 : 128)
      MouseArea { anchors.fill: parent }
      Label { id: big; x: 20; y: 12; text: Qt.formatTime(root.time, "HH:mm"); font.pixelSize: 28; color: Theme.amber }
      Label { id: date; anchors { left: big.right; leftMargin: 12; baseline: big.baseline; baselineOffset: Sys.canAlarm ? -15 : 0 } text: Qt.formatDate(root.time, "ddd d MMM").toUpperCase(); opacity: 0.8 }
      Row {
        visible: Sys.canAlarm; anchors { left: date.left; top: date.bottom; topMargin: 1 } spacing: 5
        Icon { code: 0xF0020; font.pixelSize: 15 }
        Label { text: Alarms.next ? Alarms.when(Alarms.next) : "ALARMS"; color: Theme.amber }
      }
      MouseArea { visible: Sys.canAlarm; width: 190; height: 56; onClicked: root.detail("alarm") }
      Row {
        anchors { right: parent.right; rightMargin: 20 } y: 18; spacing: 20
        Label { text: Sys.battery + "%"; color: Sys.canCharge ? Theme.amber : Theme.text; anchors.verticalCenter: parent.verticalCenter
          MouseArea { visible: Sys.canCharge; anchors { fill: parent; leftMargin: -12; rightMargin: -11; topMargin: -16; bottomMargin: -14 } onClicked: root.detail("battery") } }
        Icon { code: 0xF033E; MouseArea { anchors { fill: parent; margins: -9 } onClicked: root.lock() } }
        Icon { code: 0xF0425; MouseArea { anchors { fill: parent; margins: -9 } onClicked: root.power() } }
      }
      ListView {
        id: pages
        x: 14; y: 58; width: parent.width - 28; height: root.rows * 74 - 8
        orientation: ListView.Horizontal; clip: true; spacing: 8
        snapMode: ListView.SnapOneItem; highlightRangeMode: ListView.StrictlyEnforceRange; highlightMoveDuration: 180
        model: Math.ceil(root.tiles.length / root.perPage)
        delegate: Grid {
          id: grid
          required property int index
          width: pages.width; columns: root.columns; spacing: 8
          Repeater {
            model: root.tiles.slice(grid.index * root.perPage, (grid.index + 1) * root.perPage)
            Tile {
              required property var modelData
              width: (pages.width - (root.columns - 1) * 8) / root.columns; height: 66
              code: modelData[2]; text: modelData[1]; sub: root.sub(modelData[0]); on: root.isOn(modelData[0])
              more: root.deep.includes(modelData[0])
              onClicked: root.tap(modelData[0])
              onHeld: root.hold(modelData[0])
            }
          }
        }
      }
      Row {
        anchors { horizontalCenter: parent.horizontalCenter; top: pages.bottom; topMargin: 9 } spacing: 7
        Repeater { model: pages.count; Rectangle { required property int index; width: index === pages.currentIndex ? 18 : 6; height: 6; radius: 3; color: index === pages.currentIndex ? Theme.amber : Theme.dim } }
      }
      Flow {
        anchors { left: parent.left; right: parent.right; top: pages.bottom; leftMargin: 20; rightMargin: 20; topMargin: 25 }
        spacing: root.wide ? 20 : 0
        readonly property real cell: root.wide ? (width - 20) / 2 : width
        HudSlider { width: parent.cell; label: "BRIGHTNESS"; code: 0xF00E0; value: Sys.brightness; onMoved: v => Sys.setBrightness(Math.max(0.02, v)) }
        HudSlider { width: parent.cell; label: "VOLUME"; code: 0xF057E; value: Sys.volume; onMoved: v => Sys.setVolume(v) }
      }
    }
    Frame {
      visible: height > 100
      anchors { top: controls.bottom; topMargin: 9; left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 11; rightMargin: 11; bottomMargin: 26 }
      MouseArea { anchors.fill: parent }
      Label { x: 20; y: 17; text: "NOTIFICATIONS"; color: Theme.amber }
      Frame {
        anchors { right: parent.right; rightMargin: 20 } y: 11; width: 92; height: 28; arm: 8; cut: 3
        Label { anchors.centerIn: parent; text: "CLEAR ALL"; color: Theme.amber; font.pixelSize: 12 }
        MouseArea { anchors.fill: parent; onClicked: [...root.notes].forEach(n => n.dismiss()) }
      }
      Label { visible: root.notes.length === 0; x: 20; y: 56; text: "> nothing unread"; opacity: 0.6 }
      ListView {
        anchors { fill: parent; leftMargin: 20; rightMargin: 20; topMargin: 46; bottomMargin: 12 }
        clip: true; model: root.notes
        delegate: Swipe {
          id: note
          required property var modelData
          width: ListView.view.width; height: words.y + words.height + 11
          onGone: modelData.dismiss()
          Rectangle { y: 14; width: 8; height: 8; radius: 4; color: Theme.amber }
          Label { x: 24; y: 9; width: when.x - 34; elide: Text.ElideRight; textFormat: Text.PlainText; font.pixelSize: 12; color: Theme.amber; text: (note.modelData.appName || "SYS").toUpperCase() }
          Label { id: when; anchors.right: parent.right; y: 9; font.pixelSize: 12; opacity: 0.7; text: root.ago(root.arrived[note.modelData.id]) }
          Label { id: words; x: 24; y: 28; width: parent.width - 24; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText
            text: note.modelData.summary + (note.modelData.body ? " \u2014 " + note.modelData.body : "") }
          Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#44907040" }
          MouseArea { anchors.fill: parent; onClicked: { const a = note.modelData.actions.find(x => x.identifier === "default"); if (a) { root.open = false; a.invoke() } else note.modelData.dismiss() } }
        }
      }
    }
  }
}
