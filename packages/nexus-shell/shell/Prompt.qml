import QtQuick

// The one agent prompt. As a button it opens the agent screen.
Frame {
  id: root
  property bool button: false
  property bool busy: false // keeps the text until the last order is done
  property alias input: field
  signal opened()
  signal voice()
  signal terminal()
  signal submitted(string text)
  height: 42; arm: 14; cut: 7
  Label { id: ps; x: 13; anchors.verticalCenter: parent.verticalCenter; text: root.button ? "agent@arch ~$" : ">_"; color: Theme.amber }
  Rectangle {
    visible: root.button; anchors { left: ps.right; leftMargin: 8; verticalCenter: parent.verticalCenter }
    width: 8; height: 17; color: Theme.amber
  }
  TextInput {
    id: field
    visible: !root.button; enabled: visible; clip: true
    anchors { left: ps.right; leftMargin: 9; right: mic.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
    color: Theme.text; font.family: Theme.mono; font.pixelSize: 14
    onAccepted: if (!root.busy && text.trim() !== "") { root.submitted(text.trim()); text = "" }
    Label { visible: field.text === ""; text: "speak or type..."; opacity: 0.5; font.pixelSize: 14 }
  }
  MouseArea { visible: root.button; anchors.fill: parent; onClicked: root.opened() }
  Icon { id: mic; anchors { right: term.left; rightMargin: 22; verticalCenter: parent.verticalCenter } code: 0xF036C; MouseArea { anchors { fill: parent; margins: -11 } onClicked: root.voice() } }
  Icon { id: term; anchors { right: parent.right; rightMargin: 13; verticalCenter: parent.verticalCenter } code: 0xF018D; MouseArea { anchors { fill: parent; margins: -11 } onClicked: root.terminal() } }
}
