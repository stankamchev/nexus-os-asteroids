import QtQuick

Item {
  id: root
  property bool live: false
  readonly property var s: Link.snap
  readonly property var soc: s ? s.soc : null
  readonly property var bat: s ? s.battery : null
  property var history: ({ points: [], sleeps: [] })
  property bool byApp: false
  property int days: 1
  property var usage: null
  onByAppChanged: load()
  onDaysChanged: load()
  function load() {
    if (byApp) Link.ask("get_usage", { days: days }, r => { if (r) root.usage = r })
    Link.ask("get_battery_history", {}, r => { if (r) root.history = r }) }
  Timer { interval: 30000; repeat: true; triggeredOnStart: true; running: root.live && root.s !== null; onTriggered: root.load() }
  readonly property var sleep: history.sleeps.length ? history.sleeps[history.sleeps.length - 1] : null
  readonly property var figures: root.soc ? [
    ["GPU:", root.soc.gpu.mhz + " MHz", root.soc.gpu.mhz >= root.soc.gpu.max ? "[AT MAX]" : "/ " + root.soc.gpu.max],
    ["RAM:", root.soc.ram.used.toFixed(1) + "G / " + root.soc.ram.total.toFixed(1) + "G", "[Z " + root.soc.ram.swap.toFixed(1) + "G]"],
    ["TEMP:", (root.soc.temp.soc || 0).toFixed(0) + "\u00b0C", (d => "(" + (d >= 0 ? "+" : "") + d.toFixed(0) + "\u00b0C)")((root.soc.temp.soc || 0) - root.s.score.axes.temp.ideal)],
    ["FPS:", root.soc.fps.drawn.toFixed(0) + " / " + (root.s.screen.hz || 120), root.s.scroll ? "[SCROLL " + root.s.scroll.fps + "]" : "[HYPRLAND]"]
    ] : []
  readonly property var findings: root.s ? [
    ["CULPRIT", root.s.culprit ? root.s.culprit.name + (root.s.culprit.ma ? " ~+" + root.s.culprit.ma + " mA" : " " + root.s.culprit.cpu + "% CPU") + " [" + root.s.culprit.level.replace("IMPACT: ", "") + "]" : "none", root.s.culprit !== null],
    ["WAKEUPS", (g => g ? g.name + " " + g.wake + "/s" : "-")([...root.s.groups].sort((a, b) => b.wake - a.wake)[0]), root.s.groups.some(g => g.wake > 500)],
    ["LAST SLEEP", root.sleep ? Math.round(root.sleep.seconds / 60) + " min" + (root.sleep.ma !== null ? " at " + root.sleep.ma + " mA (ideal 65)" : ", on power") : "none of 5 min or more yet", root.sleep !== null && root.sleep.ma > 100]
    ] : []

  Flickable {
    anchors.fill: parent
    contentHeight: all.height; clip: true; boundsBehavior: Flickable.StopAtBounds
    Column {
      id: all
      width: parent.width; spacing: 7
      Panel {
        width: parent.width; height: 196; title: "\"CORE EQUILIBRIUM\" VECTOR ORBIT & THREAD MATRIX"
        Emblem { id: orbit; x: 8; y: 29; width: 166; height: 162; score: root.s ? root.s.score : null }
        Txt { x: 112; y: 31; text: "CPU " + (root.s ? root.s.psi.cpu.some.avg10.toFixed(1) + "%" : ""); font.pixelSize: 9; color: orbit.cpu > 0.3 ? Theme.alarm : Theme.mist }
        Txt { x: 8; y: 178; text: "I/O " + (root.s ? root.s.psi.io.some.avg10.toFixed(1) + "%" : ""); font.pixelSize: 9; color: orbit.store > 0.3 ? Theme.alarm : Theme.mist }
        Txt { x: 136; y: 178; text: "HEAT"; font.pixelSize: 9; color: orbit.heat > 0.3 ? Theme.alarm : Theme.mist }
        Head { x: 186; y: 31; text: "CPU0..CPU7"; font.pixelSize: 11; color: Theme.amber }
        Row {
          x: 186; y: 47; spacing: 4
          Repeater {
            model: 8
            Column {
              id: core
              required property int index
              readonly property real load: root.soc && root.soc.cpu.cores[index] !== undefined ? root.soc.cpu.cores[index] : 0
              spacing: 2
              Rectangle {
                width: 20; height: 50; color: "#ff101314"; border.width: 1; border.color: "#707F9A9C"
                Column { anchors.centerIn: parent; spacing: 1
                  Repeater { model: 9; Rectangle { required property int index; width: 15; height: 4; color: (9 - index) * 11.1 - 8 <= core.load ? Theme.amber : Theme.teal; opacity: color === Theme.teal ? 0.5 : 1 } } }
              }
              Txt { anchors.horizontalCenter: parent.horizontalCenter; text: "C" + core.index; font.pixelSize: 9; color: Theme.mist }
            }
          }
        }
        Column {
          x: 186; y: 118; width: parent.width - x - 8; spacing: 2
          Repeater {
            model: 4
            Row { required property int index; readonly property var modelData: root.figures[index] || ["", "", ""]; spacing: 5
              Txt { text: modelData[0]; color: Theme.amber } Txt { text: modelData[1] } Txt { text: modelData[2]; color: Theme.mist } }
          }
        }
      }
      Panel {
        width: parent.width; height: 244; title: "SM7635 SILICON // THERMAL SCHEMATIC"
        Die { x: 10; y: 34; width: parent.width - 20; height: 204; snap: root.s; live: root.live }
      }
      Panel {
        width: parent.width; height: 214; title: root.byApp ? "WHAT USED THE BATTERY" : "BATTERY DRAIN & WAKELOCKS"
        Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: root.byApp ? "[ GRAPH ]" : "[ BY APP ]"; color: Theme.amber
          MouseArea { anchors { fill: parent; margins: -10 } onClicked: root.byApp = !root.byApp } }
        UsageList { visible: root.byApp; x: 10; y: 34; width: parent.width - 20; height: 172; u: root.usage; days: root.days; onChosen: d => root.days = d }
        Drain { id: graph; visible: !root.byApp; x: 10; y: 34; width: parent.width - 20; height: 88; points: root.history.points; ideal: root.s ? root.s.score.axes.ma.ideal : 250 }
        Txt { visible: !root.byApp && !root.history.points.some(p => p[1] > 0); anchors.centerIn: graph; text: "NO DRAIN RECORDED YET: THE PHONE WAS ON POWER"; font.pixelSize: 10; color: Theme.mist }
        Column {
          visible: !root.byApp; x: 10; y: 127; width: parent.width - 20; spacing: 4
          Txt {
            width: parent.width; color: Theme.amber
            text: !root.bat ? "" : root.bat.ma ? "LIVE: -" + root.bat.ma + " mA [" + (root.s.score.axes.ma.penalty >= 0.4 ? "WARN" : "OK") + "] // " + root.bat.pct_hr + "%/h // " + root.bat.eta_h + " h LEFT"
              : root.bat.status.toUpperCase() + " " + root.bat.capacity + "% // " + root.bat.volts + " V // " + root.bat.temp + "\u00b0C"
          }
          Repeater {
            model: 3
            Row { required property int index; readonly property var modelData: root.findings[index] || ["", "", false]; width: parent.width; spacing: 6
              Txt { width: 84; text: "\u2022 " + modelData[0]; color: Theme.amber }
              Txt { width: parent.width - 108; text: modelData[1] }
              Txt { text: modelData[2] ? "\u26a0" : "\u2713"; color: modelData[2] ? Theme.alarm : Theme.mist } }
          }
        }
      }
    }
  }
}
