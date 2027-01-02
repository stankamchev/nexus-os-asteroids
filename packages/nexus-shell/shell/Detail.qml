import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Bluetooth

// Wi-Fi networks, Bluetooth devices, hotspot, agents, alarms and charging. The keyboard pushes it up.
PanelWindow {
  id: root
  property string page: ""
  readonly property bool open: page !== ""
  property var nets: []
  property string asking: ""
  property string busy: ""
  property string note: ""
  property string hotspotKey: ""
  readonly property var adapter: Bluetooth.defaultAdapter
  readonly property var devices: [...Bluetooth.devices.values].filter(d => d.paired || d.deviceName !== "").sort((a, b) => (b.connected - a.connected) || (b.paired - a.paired) || a.name.localeCompare(b.name))
  function close() { page = "" }
  function back() { if (asking !== "") asking = ""; else if (extra.item && extra.item.adding) extra.item.adding = false; else close() }
  function join(ssid, password) { if (busy !== "") return; asking = ""; busy = ssid; note = "CONNECTING..."; joiner.password = password; joiner.command = ["nexus-wifi", "connect", ssid]; joiner.running = true }
  function search(on) { if (adapter && adapter.enabled && !Sys.demo) adapter.discovering = on }
  onPageChanged: {
    asking = note = ""
    if (page === "wifi") scan.running = true
    if (page === "hotspot") key.running = true
    search(page === "bluetooth")
  }
  visible: open; color: Theme.base
  anchors { top: true; bottom: true; left: true; right: true }
  exclusionMode: ExclusionMode.Normal
  WlrLayershell.namespace: "nexus-detail"
  WlrLayershell.layer: WlrLayer.Top
  WlrLayershell.keyboardFocus: open ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None

  Timer { interval: 12000; repeat: true; running: root.page === "wifi" && root.asking === "" && Sys.screenOn; onTriggered: scan.running = true }
  Process {
    id: scan
    command: ["nexus-wifi", "list"]
    stdout: StdioCollector {
      onStreamFinished: root.nets = text.split("\n").filter(l => l).map(l => { const p = l.split("|"); return { used: p[0] === "1", signal: +p[1], locked: p[2] === "1", known: p[3] === "1", ssid: p.slice(4).join("|") } })
    }
  }
  Process {
    id: joiner
    property string password
    stdinEnabled: true
    onStarted: { write(password + "\n"); password = "" }
    stdout: StdioCollector {
      onStreamFinished: {
        const r = text.trim(), n = root.busy
        root.busy = ""; root.note = r.toUpperCase()
        if (r === "wrong password") root.asking = n
        scan.running = true; Sys.refresh()
      }
    }
  }
  Process {
    id: key
    command: ["nmcli", "-s", "-g", "802-11-wireless-security.psk", "con", "show", "Hotspot"]
    stdout: StdioCollector { onStreamFinished: root.hotspotKey = text.trim() }
  }
  Connections { target: Sys; function onSwChanged() { if (root.page === "hotspot") key.running = true } }

  Row {
    id: head
    x: 14; y: 12; spacing: 14
    Tap { code: 0xF0141; onClicked: root.back() }
    Label { anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 20; color: Theme.amber; text: root.page === "wifi" ? "WI-FI" : root.page === "bluetooth" ? "BLUETOOTH" : ({ agent: "AGENTS", alarm: "ALARMS", battery: "BATTERY" })[root.page] || "HOTSPOT" }
  }
  Button {
    anchors { right: parent.right; rightMargin: 14; verticalCenter: head.verticalCenter }
    visible: !["agent", "alarm", "battery"].includes(root.page); width: 84; height: 40; on: Sys.sw[root.page] === "on"
    text: Sys.waiting[root.page] ? "..." : on ? "ON" : "OFF"
    onClicked: Sys.flip(root.page)
  }
  Label { id: status; x: 18; y: 74; width: parent.width - 36; color: Theme.amber
    text: root.page === "agent" ? setup.note : extra.item ? extra.item.note : root.note || (root.page === "bluetooth" ? (root.adapter && root.adapter.discovering ? "SEARCHING..." : "") : root.page === "wifi" ? (Sys.wifiName ? "CONNECTED // " + Sys.wifiName : "NOT CONNECTED") : "") }

  Frame {
    visible: root.asking !== ""
    onVisibleChanged: if (visible) { pw.text = ""; pw.forceActiveFocus() }
    anchors { left: parent.left; right: parent.right; margins: 14 } y: 100; height: 150
    Label { x: 18; y: 16; width: parent.width - 36; text: "PASSWORD // " + root.asking; color: Theme.amber; textFormat: Text.PlainText }
    Rectangle { x: 18; y: 44; width: parent.width - 36; height: 40; radius: 4; color: "#59303030"; border { width: 1; color: Theme.dim }
      TextInput { id: pw; property bool shown: false; anchors { fill: parent; leftMargin: 10; rightMargin: 44 } verticalAlignment: TextInput.AlignVCenter; clip: true; echoMode: shown ? TextInput.Normal : TextInput.Password; inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText; color: Theme.text; font { family: Theme.mono; pixelSize: 15 } onAccepted: if (text.length >= 8) { const t = text; text = ""; root.join(root.asking, t) } }
      Icon { anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } code: pw.shown ? 0xF0209 : 0xF0208; font.pixelSize: 18; MouseArea { anchors { fill: parent; margins: -10 } onClicked: pw.shown = !pw.shown } }
    }
    Button { x: 18; y: 96; width: (parent.width - 46) / 2; height: 40; text: "CANCEL"; onClicked: root.asking = "" }
    Button { x: 28 + width; y: 96; width: (parent.width - 46) / 2; height: 40; text: "CONNECT"; on: pw.text.length >= 8; onClicked: pw.accepted() }
  }

  component Line: Rectangle {
    property alias title: t.text
    property alias info: s.text
    property int code
    property bool on
    property string action
    signal chosen()
    signal acted()
    width: ListView.view ? ListView.view.width : 0; height: 58; radius: 6
    color: ma.pressed ? Theme.dim : on ? "#59805A28" : "#40303030"
    border { width: 1; color: on ? Theme.amber : "#44907040" }
    Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; code: parent.code }
    Label { id: t; x: 50; y: 10; width: parent.width - 60 - (act.visible ? 86 : 0); font.pixelSize: 14; textFormat: Text.PlainText }
    Label { id: s; x: 50; y: 32; width: t.width; font.pixelSize: 11; opacity: 0.65 }
    MouseArea { id: ma; anchors.fill: parent; onClicked: parent.chosen() }
    Button { id: act; visible: parent.action !== ""; anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter } width: 76; height: 36; size: 11; text: parent.action; onClicked: parent.acted() }
  }
  ListView {
    visible: root.page === "wifi" && root.asking === ""
    anchors { fill: parent; topMargin: 102; leftMargin: 14; rightMargin: 14; bottomMargin: 8 }
    clip: true; spacing: 7; model: Sys.wifi ? root.nets : []
    delegate: Line {
      required property var modelData
      title: modelData.ssid; on: modelData.used
      code: modelData.signal > 75 ? 0xF0928 : modelData.signal > 50 ? 0xF0925 : modelData.signal > 25 ? 0xF0922 : 0xF091F
      info: (root.busy === modelData.ssid ? "CONNECTING" : modelData.used ? "CONNECTED" : modelData.known ? "SAVED" : modelData.locked ? "LOCKED" : "OPEN") + " // " + modelData.signal + "%"
      action: modelData.known ? "FORGET" : ""
      onActed: { Sys.run(["nexus-wifi", "forget", modelData.ssid]); again.restart() }
      onChosen: { if (modelData.used) return; if (modelData.known || !modelData.locked) root.join(modelData.ssid, ""); else { root.note = ""; root.asking = modelData.ssid } }
    }
  }
  AgentSetup {
    id: setup
    visible: live; live: root.page === "agent"
    anchors { fill: parent; topMargin: 102; leftMargin: 14; rightMargin: 14; bottomMargin: 8 }
    onLeave: root.close()
  }
  // Made when opened, gone when closed
  Loader {
    id: extra
    anchors { fill: parent; topMargin: 102; leftMargin: 14; rightMargin: 14; bottomMargin: 10 }
    source: ({ alarm: "AlarmPage.qml", battery: "BatteryPage.qml" })[root.page] || ""
  }
  Timer { id: again; interval: 1200; onTriggered: scan.running = true }
  ListView {
    visible: root.page === "bluetooth"
    anchors { fill: parent; topMargin: 102; leftMargin: 14; rightMargin: 14; bottomMargin: 66 }
    clip: true; spacing: 7; model: root.adapter && root.adapter.enabled ? root.devices : []
    delegate: Line {
      required property var modelData
      title: modelData.name; on: modelData.connected
      code: /head|audio/.test(modelData.icon) ? 0xF02CB : /keyboard/.test(modelData.icon) ? 0xF030C : /phone/.test(modelData.icon) ? 0xF011C : 0xF00AF
      info: (modelData.pairing ? "PAIRING" : modelData.connected ? "CONNECTED" : modelData.paired ? "PAIRED" : "TAP TO PAIR") + (modelData.batteryAvailable ? " // " + Math.round(modelData.battery * 100) + "%" : "")
      action: modelData.paired ? "FORGET" : ""
      onActed: modelData.forget()
      onChosen: { if (modelData.connected) modelData.disconnect(); else if (modelData.paired) modelData.connect(); else { modelData.trusted = true; modelData.pair() } }
    }
  }
  Button {
    visible: root.page === "bluetooth" && root.adapter !== null && root.adapter.enabled
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 14 } height: 44
    text: root.adapter && root.adapter.discovering ? "STOP SEARCH" : "SEARCH FOR DEVICES"
    onClicked: root.search(!root.adapter.discovering)
  }
  Column {
    visible: root.page === "hotspot"
    anchors { left: parent.left; right: parent.right; margins: 18 } y: 104; spacing: 12
    Label { text: "NAME // Nexus-3a"; font.pixelSize: 15 }
    Label { text: "PASSWORD // " + (root.hotspotKey || "made when first switched on"); width: parent.width; font.pixelSize: 15 }
    Label { width: parent.width; wrapMode: Text.Wrap; opacity: 0.65; text: "Shares mobile data over Wi-Fi. The phone leaves its own Wi-Fi network while this is on." }
  }
}
