import QtQuick

Item {
  id: root
  property int tab: 1
  property int want: 0
  property bool live: false
  readonly property var s: Link.snap
  onLiveChanged: Link.watching = live
  Component.onCompleted: Link.watching = live
  property alias topology: topo.item
  property alias dossier: cases
  property alias overview: base
  function open(t, n) { want = n; tab = t }

  Panel {
    id: header
    x: 10; y: 8; width: parent.width - 20; height: 56
    Canvas {
      x: 12; y: 11; width: 34; height: 34
      onPaint: {
        const c = getContext("2d"); c.reset(); c.fillStyle = "#D99B4E"
        c.beginPath(); c.moveTo(17, 1); c.lineTo(33, 33); c.quadraticCurveTo(25, 28, 21.5, 27); c.quadraticCurveTo(22, 19, 17, 19); c.quadraticCurveTo(12, 19, 12.5, 27); c.quadraticCurveTo(9, 28, 1, 33); c.closePath(); c.fill()
      }
    }
    Head { x: 56; y: 8; text: "PERF_GUARD v" + (root.s ? root.s.version : "-") + " // SYS_DIAGNOSTICS"; font.pixelSize: 15 }
    Txt {
      x: 56; y: 31; width: parent.width - 148; font.pixelSize: 10; color: Link.problem ? Theme.alarm : Theme.amber
      text: Link.problem ? Link.problem.toUpperCase() : !root.s ? "CONNECTING" : (root.s.battery.ma ? "DISCHARGING [-" + root.s.battery.ma + " mA / " + (root.s.battery.mw / 1000).toFixed(1) + " W]" : root.s.battery.status.toUpperCase() + (root.s.battery.charger && root.s.battery.status === "Charging" ? " [+" + root.s.battery.charger.now_w.toFixed(1) + " W" + (root.s.battery.charger.slow ? ", SLOW CHARGER]" : "]") : "")) + " \u00b7 " + root.s.profile.toUpperCase()
    }
    Txt {
      readonly property var g: root.s ? root.s.guard : null
      readonly property bool safe: g !== null && g.slot === "B" && g.nv === 4 && g.nv_ro === 4
      anchors { right: parent.right; rightMargin: 10 } y: 31; font.pixelSize: 10; color: safe ? Theme.mist : Theme.alarm
      text: g ? "[SLOT_" + (g.slot || "?") + " RO " + g.nv_ro + "/" + g.nv + "]" : ""
    }
  }
  Item {
    id: body
    anchors { top: header.bottom; topMargin: 7; left: parent.left; leftMargin: 10; right: parent.right; rightMargin: 10; bottom: dock.top; bottomMargin: 7 }
    BaselineView { id: base; anchors.fill: parent; visible: root.tab === 1; live: root.live && visible }
    Loader { id: topo; anchors.fill: parent; active: root.tab === 2; sourceComponent: TopologyView { live: root.live; onOpenCase: n => root.open(3, n) } }
    DossierView { id: cases; anchors.fill: parent; visible: root.tab === 3; live: root.live && visible; want: root.want }
  }
  Row {
    id: dock
    anchors { left: parent.left; leftMargin: 10; right: parent.right; rightMargin: 10; bottom: parent.bottom; bottomMargin: 6 }
    height: 44; spacing: 6
    Repeater {
      model: ["BASELINE", "TOPOLOGY", "DOSSIER"]
      Panel {
        id: key
        required property int index
        required property string modelData
        readonly property bool on: root.tab === index + 1
        width: (dock.width - 12) / 3; height: 44; cut: 10; lit: on; fill: on ? "#ff2a2216" : Theme.glass
        Rectangle { visible: key.on; x: 12; width: parent.width - 24; height: 3; color: Theme.amber }
        Rectangle { visible: key.on; x: 12; y: 3; width: parent.width - 24; height: 5; color: "#30D99B4E" }
        Head { anchors.centerIn: parent; text: "[ 0" + (key.index + 1) + " // " + key.modelData + " ]"; font.pixelSize: 12; color: key.on ? Theme.gold : Theme.mist }
        MouseArea { anchors.fill: parent; onClicked: { root.want = 0; root.tab = key.index + 1 } }
      }
    }
  }
}
