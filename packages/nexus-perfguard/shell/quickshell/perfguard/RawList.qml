import QtQuick

// Every process as plain rows, to search and sort.
Item {
  id: root
  property bool live: false
  property string sort: "impact"
  property var rows: []
  signal picked(int pid)
  function load() { Link.ask("get_processes", { sort: sort, query: search.text, limit: 400 }, r => { if (r) root.rows = r }) }
  onSortChanged: load()
  Timer { interval: 3000; repeat: true; triggeredOnStart: true; running: root.live; onTriggered: root.load() }
  Rectangle {
    id: box
    width: parent.width; height: 32; color: "#ff101314"; border.width: 1; border.color: search.activeFocus ? Theme.amber : Theme.line
    TextInput { id: search; anchors { fill: parent; leftMargin: 9; rightMargin: 9 } verticalAlignment: TextInput.AlignVCenter; clip: true; color: Theme.gold; font { family: Theme.mono; pixelSize: 12 } inputMethodHints: Qt.ImhNoPredictiveText; onTextChanged: root.load() }
    Txt { visible: !search.text; anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 9 } text: "search name, unit or PID"; color: Theme.mist }
  }
  Row {
    id: sorts
    y: 38; spacing: 4
    Repeater {
      model: ["impact", "cpu", "rss", "io", "wake", "name"]
      Key { required property string modelData; width: (root.width - 20) / 6; height: 28; label: modelData.toUpperCase(); primary: root.sort === modelData; onTapped: root.sort = modelData }
    }
  }
  ListView {
    anchors { fill: parent; topMargin: 72 }
    clip: true; model: root.rows.length; reuseItems: true; boundsBehavior: Flickable.StopAtBounds
    delegate: Item {
      id: row
      required property int index
      readonly property var p: root.rows[index] || null
      width: ListView.view.width; height: 34
      Rectangle { width: parent.width; height: 1; color: "#30506a6c" }
      Txt { x: 2; y: 3; width: parent.width - 150; text: row.p ? row.p.name : ""; color: row.p && row.p.level !== "OK" ? Theme.amber : Theme.gold; font.pixelSize: 12 }
      Txt { x: 2; y: 18; width: parent.width - 150; text: row.p ? row.p.pid + " \u00b7 " + row.p.unit : ""; font.pixelSize: 9; color: Theme.mist }
      Txt { anchors.right: parent.right; y: 3; text: row.p ? row.p.cpu + "%  " + row.p.rss + " MB" : "" }
      Txt { anchors.right: parent.right; y: 18; text: row.p ? row.p.io + " MB/s  " + row.p.wake + "/s" : ""; font.pixelSize: 9; color: Theme.mist }
      MouseArea { anchors.fill: parent; onClicked: if (row.p) root.picked(row.p.pid) }
    }
  }
}
