import QtQuick

Item {
  id: root
  property int tab: 1
  property int want: 0
  property bool live: false
  readonly property var s: Link.snap
  property alias hub: hub
  property alias crashes: crashes
  property alias modules: modules
  property alias log: log
  onLiveChanged: Link.watching = live
  Component.onCompleted: Link.watching = live
  function open(t, n) { want = n; tab = t }
  function offer(n) { open(2, n); crashes.fixNow(n) }

  Panel {
    x: 10; y: 8; width: parent.width - 20; height: 60; id: header
    Repeater { // corner brackets
      model: 4
      Item {
        required property int index
        readonly property bool r: index % 2 === 1
        readonly property bool b: index > 1
        x: r ? header.width - 18 : 6; y: b ? header.height - 18 : 6; width: 12; height: 12
        Rectangle { y: parent.b ? 11 : 0; width: 12; height: 1; color: Theme.amber }
        Rectangle { x: parent.r ? 11 : 0; width: 1; height: 12; color: Theme.amber }
      }
    }
    Arch { x: 14; y: 13 }
    Head { x: 58; y: 10; text: "FAULT_GUARD // SELF-HEAL ENGINE"; font.pixelSize: 15 }
    Txt {
      x: 58; y: 34; width: parent.width - 176; font.pixelSize: 10; color: Link.problem || root.s && root.s.open ? Theme.alarm : Theme.amber
      text: Link.problem ? Link.problem.toUpperCase() : !root.s ? "CONNECTING" : (root.s.open ? root.s.open + " ACTIVE FAULT" + (root.s.open > 1 ? "S" : "") : "NO FAULTS") + (root.s.repairing ? " \u00b7 REPAIRING #" + String(root.s.repairing).padStart(3, "0") : " \u00b7 WATCHING")
    }
    Txt {
      readonly property var g: root.s ? root.s.guard : null
      readonly property bool safe: g !== null && g.slot === "B" && g.nv === 4 && g.nv_ro === 4
      anchors { right: parent.right; rightMargin: 14 } y: 34; font.pixelSize: 10; color: safe ? Theme.mist : Theme.alarm
      text: g ? "[SLOT_" + (g.slot || "?") + (safe ? " // SAFE]" : " // CHECK]") : ""
    }
  }
  Item {
    anchors { top: header.bottom; topMargin: 7; left: parent.left; leftMargin: 10; right: parent.right; rightMargin: 10; bottom: dock.top; bottomMargin: 7 }
    HubView { id: hub; anchors.fill: parent; visible: root.tab === 1; live: root.live && visible; onOpenCase: n => root.open(2, n); onAsk: n => root.offer(n) }
    CrashView { id: crashes; anchors.fill: parent; visible: root.tab === 2; live: root.live && visible; want: root.want }
    ModulesView { id: modules; anchors.fill: parent; visible: root.tab === 3; live: root.live && visible; onOpenCase: n => root.open(2, n) }
    LogView { id: log; anchors.fill: parent; visible: root.tab === 4; live: root.live && visible; onOpenCase: n => root.open(2, n) }
  }
  Row {
    id: dock
    anchors { left: parent.left; leftMargin: 10; right: parent.right; rightMargin: 10; bottom: parent.bottom; bottomMargin: 6 }
    height: 44; spacing: 5
    Repeater {
      model: ["1:RSI_HUB", "2:CRASHES", "3:MODULES", "4:PATCH_LOG"]
      Panel {
        id: key
        required property int index
        required property string modelData
        readonly property bool on: root.tab === index + 1
        width: (dock.width - 15) / 4; height: 44; cut: 9; lit: on; fill: on ? Theme.amber : Theme.glass
        Head { anchors.centerIn: parent; text: key.on ? key.modelData : "[" + key.modelData + "]"; font.pixelSize: 12; color: key.on ? "#1a1408" : Theme.mist }
        MouseArea { anchors.fill: parent; onClicked: { root.want = 0; root.tab = key.index + 1 } }
      }
    }
  }
}
