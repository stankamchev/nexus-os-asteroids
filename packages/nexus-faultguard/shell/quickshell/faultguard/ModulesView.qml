import QtQuick

Item {
  id: root
  property bool live: false
  property var rows: []
  property string pick: "ALL"
  property bool busy: false
  property string told: ""
  signal openCase(int n)
  readonly property var shown: rows.filter(r => pick === "ALL" ? r[2] !== "OK" : r[0] === pick)
  readonly property int bad: rows.filter(r => r[2] === "BAD").length
  function load() { Link.ask("get_inventory", {}, r => { if (r) root.rows = r }) }
  onLiveChanged: if (live) load()
  Connections { target: Link; function onSnapChanged() { if (root.live) root.load() } }
  Panel {
    anchors.fill: parent; title: "MODULES & SERVICES // " + root.rows.length + " WATCHED"
    Flow {
      id: chips
      x: 10; y: 35; width: parent.width - 20; spacing: 6
      Repeater {
        model: [["ALL", "TO LOOK AT"], ["KERNEL", "KERNEL"], ["SYSTEMD", "SERVICES"], ["HYPR", "SCREEN"], ["COREDUMPS", "PROGRAMS"], ["PACKAGES", "PACKAGES"]]
        Key { required property var modelData; width: (chips.width - 12) / 3; height: 32; label: modelData[1]; primary: root.pick === modelData[0]; onTapped: root.pick = modelData[0] }
      }
    }
    ListView {
      id: list
      anchors { left: parent.left; right: parent.right; top: chips.bottom; bottom: check.top; margins: 10 }
      clip: true; model: root.shown.length; boundsBehavior: Flickable.StopAtBounds; spacing: 4
      delegate: Rectangle {
        id: row
        required property int index
        readonly property var r: root.shown[index] || ["", "", "OK", ""]
        width: ListView.view.width; height: 42; radius: 2; color: r[2] === "BAD" ? "#503a1c18" : "#302B3E42"
        Rectangle { width: 3; height: parent.height; color: row.r[2] === "BAD" ? Theme.alarm : row.r[2] === "NOTE" ? Theme.amber : Theme.mist }
        Txt { x: 11; y: 6; width: parent.width - 60; text: row.r[1] }
        Txt { x: 11; y: 23; width: parent.width - 20; text: row.r[3]; font.pixelSize: 9; color: Theme.mist }
        Head { anchors { right: parent.right; rightMargin: 9 } y: 5; text: row.r[2] === "BAD" ? "FAULT" : row.r[2]; font.pixelSize: 11; color: row.r[2] === "BAD" ? Theme.alarm : row.r[2] === "NOTE" ? Theme.amber : Theme.mist }
        MouseArea { anchors.fill: parent; enabled: row.r[2] === "BAD"; onClicked: { const m = row.r[3].match(/case #(\d+)/); if (m) root.openCase(parseInt(m[1])) } }
      }
      Txt { anchors.centerIn: parent; visible: root.rows.length > 0 && root.shown.length === 0; text: "NOTHING NEEDS A LOOK"; color: Theme.mist }
    }
    Key {
      id: check
      anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 } height: 44; on: !root.busy
      label: root.busy ? "CHECKING..." : root.told || "[ CHECK LIBRARIES & PACKAGES NOW ]"
      onTapped: { root.busy = true; Link.ask("run_audit", {}, (r, e) => { root.busy = false; root.told = e ? e : r.found ? r.found + " PROBLEMS FOUND" : "ALL FINE"; hush.restart(); root.load() }) }
      Timer { id: hush; interval: 4000; onTriggered: root.told = "" }
    }
  }
}
