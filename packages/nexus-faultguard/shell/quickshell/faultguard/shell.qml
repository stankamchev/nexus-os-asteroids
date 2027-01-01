//@ pragma AppId nexus-faultguard
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
  id: app
  // An update replaces these files one by one. Reload once, when the new daemon answers.
  settings.watchFiles: false
  property string version: ""
  Connections {
    target: Link
    function onSnapChanged() {
      const v = Link.snap ? Link.snap.version : ""
      if (app.version !== "" && v !== "" && v !== app.version) renew.start()
      if (app.version === "" && v !== "" && Quickshell.env("FAULTGUARD_OFFER") && !renewed.again) { renewed.again = true; main.offer(main.want) }
      if (v !== "") app.version = v
    }
  }
  PersistentProperties { id: renewed; reloadableId: "renewed"; property bool again: false } // ask once, not after every update
  Timer { id: renew; interval: 1500; onTriggered: Quickshell.reload(true) }
  FloatingWindow {
    title: "FAULT_GUARD"
    color: "#b80c1113"
    implicitWidth: 405; implicitHeight: 819
    onVisibleChanged: if (!visible) Qt.quit()
    Main {
      id: main
      anchors.fill: parent
      // Ask for live data only while this window is the one in front.
      live: ToplevelManager.activeToplevel !== null && ToplevelManager.activeToplevel.appId === "nexus-faultguard"
      tab: parseInt(Quickshell.env("FAULTGUARD_TAB")) || 1
      want: parseInt(Quickshell.env("FAULTGUARD_CASE")) || 0
    }
  }
  IpcHandler {
    target: "faultguard"
    function open(tab: int, number: int): void { main.open(tab, number) } // `faultguard ui` brings the window forward
    function offer(number: int): void { main.offer(number) } // the known repair, with a question
  }
}
