import QtQuick

// Every menu and question. `show` takes { title, text, field, select, rows: [{icon, label, note, mark, warn, on, run, drop}], yes, warn, done }
Item {
  id: root
  property var q: null
  property bool open: false
  property string trouble: ""
  function show(what) { trouble = ""; q = what; open = true; if (what.field !== undefined) { input.text = what.field; input.forceActiveFocus(); input.select(0, what.select === undefined ? input.text.length : what.select) } else card.forceActiveFocus() }
  function hide() { open = false; input.focus = false }
  function accept() {
    if (!q.done) { hide(); return }
    if (q.field === undefined) { hide(); q.done(); return }
    if (input.text.trim() === "") { trouble = "Type a name first."; return }
    q.done(input.text.trim(), why => { if (why) trouble = why; else hide() })
  }
  visible: shade.opacity > 0
  Rectangle { id: shade; anchors.fill: parent; color: "#b0000000"; opacity: root.open ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 130 } } MouseArea { anchors.fill: parent; onClicked: root.hide() } }
  Rectangle {
    id: card
    width: parent.width; height: Math.min(col.height + 26, parent.height - 30); radius: 16; color: Theme.sheet; border { color: "#6E502B"; width: 1 } clip: true
    y: root.open ? parent.height - height + 12 : parent.height; Behavior on y { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
    MouseArea { anchors.fill: parent }
    Flickable {
      anchors { fill: parent; bottomMargin: 12 } contentHeight: col.height + 14; interactive: contentHeight > height; boundsBehavior: Flickable.StopAtBounds
      Column {
        id: col
        width: parent.width; topPadding: 16; bottomPadding: 2; spacing: 0
        Txt { x: 20; width: parent.width - 40; height: 30; text: root.q ? root.q.title : ""; color: Theme.amber; font.pixelSize: 13; elide: Text.ElideMiddle }
        Txt { x: 20; width: parent.width - 40; visible: text !== ""; text: root.q && root.q.text || ""; wrapMode: Text.Wrap; elide: Text.ElideNone; color: Theme.text; font { family: Theme.sans; pixelSize: 15 } lineHeight: 1.25; bottomPadding: 14 }
        Rectangle {
          x: 20; width: parent.width - 40; height: 48; radius: 8; color: Theme.base; border.color: root.trouble ? Theme.warn : Theme.amber; visible: root.q !== null && root.q.field !== undefined
          TextInput { id: input; anchors { fill: parent; leftMargin: 14; rightMargin: 14 } verticalAlignment: TextInput.AlignVCenter; clip: true; color: Theme.text; selectionColor: "#8a6430"; selectedTextColor: Theme.text; inputMethodHints: Qt.ImhNoPredictiveText; font { family: Theme.mono; pixelSize: 15 } onAccepted: root.accept(); onTextEdited: root.trouble = "" }
        }
        Txt { x: 20; width: parent.width - 40; visible: root.trouble !== ""; text: root.trouble; color: Theme.warn; topPadding: 8; wrapMode: Text.Wrap; font { family: Theme.sans; pixelSize: 13 } }
        Repeater {
          model: root.q && root.q.rows || []
          Item {
            id: row
            required property var modelData
            readonly property bool on: modelData.on !== false
            width: col.width; height: 52; opacity: on ? 1 : 0.35
            Rectangle { anchors.fill: parent; color: "#ffffff"; opacity: rm.pressed ? 0.07 : 0 }
            Ic { x: 20; anchors.verticalCenter: parent.verticalCenter; name: row.modelData.icon || ""; s: 21 }
            Txt { x: row.modelData.flat ? 20 : 56; width: parent.width - 20 - x - note.width - (row.modelData.drop ? 40 : 0) - (row.modelData.mark ? 30 : 0); anchors.verticalCenter: parent.verticalCenter; text: row.modelData.label; color: row.modelData.warn ? Theme.warn : Theme.text; font { family: Theme.sans; pixelSize: 15 } }
            Txt { id: note; anchors { right: parent.right; rightMargin: row.modelData.drop ? 56 : 20; verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, col.width * 0.62); elide: Text.ElideMiddle; text: row.modelData.note || ""; color: Theme.soft; font.pixelSize: 12 }
            Ic { visible: !!row.modelData.mark; anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter } name: "check"; s: 20 }
            MouseArea { id: rm; anchors.fill: parent; enabled: row.on && !!row.modelData.run; onClicked: { root.hide(); row.modelData.run() } }
            Tap { visible: !!row.modelData.drop; icon: "close"; s: 16; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } onTapped: { root.hide(); row.modelData.drop() } }
          }
        }
        Row {
          visible: root.q !== null && !!root.q.yes; x: 20; topPadding: 16; bottomPadding: 10; spacing: 10
          Repeater {
            model: root.q && root.q.yes ? ["Cancel", root.q.yes] : []
            Rectangle {
              required property int index
              required property string modelData
              width: (col.width - 50) / 2; height: 46; radius: 8; color: index === 0 ? Theme.raised : root.q.warn ? Theme.warn : Theme.amber; opacity: bm.pressed ? 0.7 : 1
              Txt { anchors.centerIn: parent; text: modelData; color: index === 0 ? Theme.text : "#1a1408"; font { family: Theme.sans; pixelSize: 15; weight: Font.DemiBold } }
              MouseArea { id: bm; anchors.fill: parent; onClicked: index === 0 ? root.hide() : root.accept() }
            }
          }
        }
      }
    }
  }
}
