import QtQuick

// What used the battery. The sum is measured, the shares are estimates.
Item {
  id: root
  property var u: null
  property int days: 1
  signal chosen(int days)
  readonly property var rows: u ? u.rows : []
  Row {
    spacing: 6
    Key { width: 78; height: 26; label: "TODAY"; primary: root.days === 1; onTapped: root.chosen(1) }
    Key { width: 78; height: 26; label: "7 DAYS"; primary: root.days === 7; onTapped: root.chosen(7) }
  }
  Txt { anchors.right: parent.right; y: 1; text: root.rows.length ? root.u.pct + "% in " + (root.u.seconds / 3600).toFixed(1) + " h" : ""; color: Theme.amber }
  Txt { anchors.right: parent.right; y: 14; visible: root.rows.length > 0; text: "on battery \u00b7 estimates"; font.pixelSize: 9; color: Theme.mist }
  Txt { visible: root.rows.length === 0; width: parent.width; y: 86; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 10; color: Theme.mist; text: "NOTHING YET: THE PHONE HAS BEEN ON THE CABLE" }
  ListView {
    anchors { fill: parent; topMargin: 33 }
    clip: true; model: root.rows.length; boundsBehavior: Flickable.StopAtBounds
    delegate: Item {
      id: row
      required property int index
      readonly property var r: root.rows[index] || { name: "", pct: 0, app: false }
      width: ListView.view.width; height: 23
      Rectangle { y: 18; width: parent.width; height: 2; color: "#40506a6c" }
      Rectangle { y: 18; height: 2; width: parent.width * row.r.pct / Math.max(0.1, root.rows[0] ? root.rows[0].pct : 1); color: row.r.app ? Theme.amber : Theme.mist }
      Txt { y: 2; width: parent.width - 60; text: row.r.name; color: row.r.app ? Theme.gold : Theme.mist }
      Txt { anchors.right: parent.right; y: 2; text: row.r.pct < 0.1 ? "<0.1%" : row.r.pct.toFixed(1) + "%"; color: row.r.app ? Theme.gold : Theme.mist }
    }
  }
}
