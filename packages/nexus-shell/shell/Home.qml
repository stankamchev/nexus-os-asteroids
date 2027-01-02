import QtQuick
import Quickshell

// Home screen contents. The space above the first card shows the wallpaper.
Item {
  id: root
  property var notes: []
  property var dock: []
  property real screenY: 0 // where this window starts on the screen
  signal openAgent()
  signal openApps()
  readonly property string art: "                 -`\n                .o+`\n               `ooo/\n              `+oooo:\n             `+oooooo:\n             -+oooooo+:\n           `/:-:++oooo+:\n          `/++++/+++++++:\n         `/++++++++++++++:\n        `/+++ooooooooooooo/`\n       ./ooosssso++osssssso+`\n      .oossssso-````/ossssss+`\n     -osssssso.      :ssssssso.\n    :osssssss/        osssso+++.\n   /ossssssss/        +ssssooo/-\n `/ossssso+/:-        -:/+osssso+-\n`+sso+:-`                 `.-/+oso:\n`++:.                           `-/+/"
  MouseArea {
    anchors.fill: parent
    property real y0
    onPressed: m => y0 = m.y
    onReleased: m => { if (y0 - m.y > 70) root.openApps() }
  }
  Column {
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 11; rightMargin: 11; bottomMargin: 8 }
    spacing: 13
    Frame {
      width: parent.width; height: 194; notch: true; backTop: root.screenY
      Text { x: 12; y: 20; text: root.art; color: Theme.amber; font.family: Theme.mono; font.pixelSize: 7; lineHeight: 0.95; textFormat: Text.PlainText }
      Column {
        x: 192; y: 18; width: parent.width - x - 8
        spacing: 1
        Label { width: parent.width; font.pixelSize: 11; color: Theme.amber; text: (Sys.info.user || "") + "@nexus" }
        Label { width: parent.width; font.pixelSize: 11; color: Theme.dim; text: "-----------------------"; elide: Text.ElideNone; clip: true }
        Repeater {
          model: [["OS", "Arch Linux ARM"], ["Host", Sys.info.host], ["Kernel", Sys.info.kernel], ["WM", "Hyprland"], ["Uptime", Sys.info.up], ["Mem", Sys.info.mem], ["Pkgs", Sys.info.pkgs]]
          Label { required property var modelData; width: parent.width; font.pixelSize: 11; textFormat: Text.StyledText; text: "<font color='#D99B4E'>" + modelData[0] + ":</font> " + (modelData[1] || "-") }
        }
        Item { width: 1; height: 6 }
        Row { Repeater { model: ["#3A3D3F", "#C8552F", "#8FB573", "#E8AE55", "#4F9AA3", "#C76B5A", "#6FC3BF", "#E8E0D0"]; Rectangle { required property string modelData; width: 15; height: 18; color: modelData } } }
      }
    }
    Frame {
      width: parent.width; height: 152; notch: true; backTop: root.screenY
      Label { x: 16; y: 14; text: "[ AGENT // LIVE BRIEF ]"; font.pixelSize: 14; color: Theme.amber }
      Rectangle { x: trace.x - 15; y: 20; width: 8; height: 8; radius: 4; color: Sys.failed ? Theme.warn : Theme.amber }
      Wave { id: trace; count: 21; spacing: 1; x: parent.width - 16 - width; y: 15; height: 18 }
      Column {
        y: 38; x: 16; width: parent.width - 32
        Repeater {
          model: [
            root.notes.length ? root.notes.length + " unread \u2014 " + root.notes[root.notes.length - 1].summary : "COMMS \u2014 nothing unread",
            "PACMAN \u2014 " + (Sys.updates ? Sys.updates + " updates waiting" : "no updates listed"),
            Sys.sw.fault || Sys.sw.perf || "SYS // " + Sys.temp + "\u00b0C \u00b7 BAT " + Sys.battery + "% \u00b7 " + Sys.failed + " errors"
          ]
          Item {
            required property string modelData
            required property int index
            width: parent.width; height: 35
            Rectangle { width: parent.width; height: 1; color: "#55907040" }
            Label { anchors.verticalCenter: parent.verticalCenter; text: "0" + (index + 1); color: Theme.amber }
            Label { x: 26; width: parent.width - 26; anchors.verticalCenter: parent.verticalCenter; text: modelData; textFormat: Text.PlainText; color: index === 2 && (Sys.sw.fault || Sys.sw.perf) ? Theme.amber : Theme.text }
            MouseArea { anchors.fill: parent; enabled: index === 2; onClicked: { const app = Sys.sw.fault ? "faultguard" : "perfguard"; Sys.run(["sh", "-c", "command -v " + app + " >/dev/null && exec " + app + " ui"]) } }
          }
        }
      }
    }
    Row {
      width: parent.width; spacing: 11
      Repeater {
        model: [
          ["BRIEF ME", "Give me a short brief of this phone: failed services, battery, storage and pending package updates. Only read, change nothing."],
          ["APPLY PATCH", "List the pending pacman updates and flag anything risky for this phone. Do not install anything until I say yes."],
          ["RUN AUDIT", "Audit this phone's health and security. Only read, change nothing, and list what you would fix."]
        ]
        Frame {
          required property var modelData
          width: (parent.width - 22) / 3; height: 42; arm: 13; cut: 7; backTop: root.screenY
          fill: chip.pressed ? Theme.dim : Theme.glass
          Label { anchors.centerIn: parent; text: "[ " + modelData[0] + " ]"; font.pixelSize: 12; color: Theme.amber }
          MouseArea { id: chip; anchors.fill: parent; onClicked: { Sys.home(); Sys.ask(modelData[1]) } }
        }
      }
    }
    Item { width: 1; height: 62 }
    Row {
      width: parent.width
      Repeater {
        model: root.dock
        Item {
          required property var modelData
          width: parent.width / root.dock.length; height: 72
          Tap { anchors.horizontalCenter: parent.horizontalCenter; code: modelData.code; backTop: root.screenY; onClicked: modelData.app ? Sys.launch(modelData.app) : root.openApps() }
          Label { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter } text: modelData.name; font.pixelSize: 11 }
        }
      }
    }
    Prompt { width: parent.width; button: true; backTop: root.screenY; onOpened: root.openAgent(); onVoice: { root.openAgent(); if (Sys.agent !== "" || Sys.canDo) Sys.toggleVoice() } onTerminal: Sys.ask("") }
  }
}
