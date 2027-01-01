import QtQuick

// Everything that ever went wrong, and how it ended.
Item {
  id: root
  property bool live: false
  property var rows: []
  property bool learned: false
  property var rules: []
  property string sure: ""
  signal openCase(int n)
  function load() { Link.ask("list_cases", { closed: true, limit: 200 }, r => { if (r) root.rows = r }); Link.ask("get_rules", {}, r => { if (r) root.rules = r }) }
  onLiveChanged: if (live) load()
  Connections { target: Link; function onSnapChanged() { if (root.live) root.load() } }
  Panel {
    anchors.fill: parent; title: root.learned ? "LEARNED // " + root.rules.length + (root.rules.length === 1 ? " REPAIR" : " REPAIRS") : "PATCH LOG // " + root.rows.length + " CASES"
    Row {
      id: pick
      x: 10; y: 35; width: parent.width - 20; spacing: 6
      Key { width: (pick.width - 6) / 2; height: 32; label: "CASES"; primary: !root.learned; onTapped: root.learned = false }
      Key { width: (pick.width - 6) / 2; height: 32; label: "LEARNED"; primary: root.learned; onTapped: root.learned = true }
    }
    ListView {
      visible: root.learned
      anchors { fill: parent; margins: 10; topMargin: 75; bottomMargin: 36 }
      clip: true; model: root.rules.length; boundsBehavior: Flickable.StopAtBounds; spacing: 5
      delegate: Rectangle {
        id: rule
        required property int index
        readonly property var r: root.rules[index] || null
        width: ListView.view.width; height: what.height + 46; radius: 2; color: "#302B3E42"; border.width: 1; border.color: "#50506a6c"
        MouseArea { anchors.fill: parent; onClicked: root.openCase(rule.r.case) }
        Txt { x: 11; y: 8; width: parent.width - 110; text: rule.r ? rule.r.title : "" }
        Head { anchors { right: parent.right; rightMargin: 9 } y: 7; text: !rule.r ? "" : root.sure === rule.r.fp ? "[ SURE? ]" : "[ FORGET ]"; font.pixelSize: 12; color: Theme.amber
          MouseArea { anchors { fill: parent; margins: -9 } onClicked: if (root.sure === rule.r.fp) { root.sure = ""; Link.ask("forget_rule", { fp: rule.r.fp }, () => root.load()) } else root.sure = rule.r.fp } }
        Txt { id: what; x: 11; y: 26; width: parent.width - 22; wrapMode: Text.Wrap; maximumLineCount: 3; color: Theme.gold; text: rule.r ? rule.r.note : "" }
        Txt { x: 11; anchors { bottom: parent.bottom; bottomMargin: 6 } width: parent.width - 22; font.pixelSize: 10; color: Theme.mist
          text: !rule.r ? "" : "case #" + String(rule.r.case).padStart(3, "0") + " \u00b7 " + (rule.r.held ? "lasts" : "new, being watched") + (rule.r.bad ? " \u00b7 came back " + rule.r.bad + "x" : "") }
      }
      Txt { anchors.centerIn: parent; width: parent.width - 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; elide: Text.ElideNone; visible: root.rules.length === 0; text: "Nothing yet. When a repair works, it is remembered here and offered again."; color: Theme.mist }
    }
    ListView {
      visible: !root.learned
      anchors { fill: parent; margins: 10; topMargin: 75; bottomMargin: 36 }
      clip: true; model: root.rows.length; boundsBehavior: Flickable.StopAtBounds; spacing: 5
      delegate: Rectangle {
        id: row
        required property int index
        readonly property var r: root.rows[index] || null
        readonly property bool open: r !== null && r.status === "OPEN"
        width: ListView.view.width; height: 58; radius: 2; color: open ? "#402a1c18" : "#302B3E42"; border.width: 1; border.color: open ? "#80C85A32" : "#50506a6c"
        Head { x: 11; y: 7; text: row.r ? "#" + String(row.r.case).padStart(3, "0") : ""; color: Theme.amber }
        Txt { x: 54; y: 8; width: parent.width - 124; text: row.r ? row.r.title + (row.r.count > 1 ? " \u00d7" + row.r.count : "") : "" }
        Head { anchors { right: parent.right; rightMargin: 9 } y: 7; text: row.open ? "OPEN" : "DONE"; font.pixelSize: 12; color: row.open ? Theme.alarm : Theme.mist }
        Txt { x: 54; y: 25; width: parent.width - 64; font.pixelSize: 10; color: Theme.mist; text: row.r ? Qt.formatDateTime(new Date(row.r.first * 1000), "dd MMM hh:mm") + " \u00b7 " + row.r.layer + (row.r.android ? " \u00b7 ANDROID" : "") + " \u00b7 " + row.r.code : "" }
        Txt { x: 54; y: 40; width: parent.width - 64; font.pixelSize: 10; color: Theme.gold; text: row.r ? (row.open ? (row.r.repair === "running" ? "Your agent is at work." : row.r.repair === "undone" ? "The repair was undone." : "Waiting for you. The report is saved.") : (row.r.repair === "done" ? "Repaired, can be undone: " : row.r.repair === "undone" ? "Repair undone: " : "") + (row.r.note || "No note.")) : "" }
        MouseArea { anchors.fill: parent; onClicked: root.openCase(row.r.case) }
      }
      Txt { anchors.centerIn: parent; visible: root.rows.length === 0; text: "NOTHING HAS GONE WRONG YET"; color: Theme.mist }
    }
    Txt { x: 12; anchors { bottom: parent.bottom; bottomMargin: 12 } width: parent.width - 24; font.pixelSize: 10; color: Theme.mist; text: "Reports: Documents / FaultGuard / reports" }
  }
}
