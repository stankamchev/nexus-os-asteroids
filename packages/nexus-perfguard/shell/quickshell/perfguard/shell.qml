//@ pragma AppId nexus-perfguard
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
      if (v !== "") app.version = v
    }
  }
  Timer { id: renew; interval: 1500; onTriggered: Quickshell.reload(true) }
  FloatingWindow {
    title: "PERF_GUARD"
    color: "#b80c1113"
    implicitWidth: 405; implicitHeight: 819
    onVisibleChanged: if (!visible) Qt.quit()
    Main {
      id: main
      anchors.fill: parent
      // Ask for live data only while this window is the one in front.
      live: ToplevelManager.activeToplevel !== null && ToplevelManager.activeToplevel.appId === "nexus-perfguard"
      tab: parseInt(Quickshell.env("PERFGUARD_TAB")) || 1
      want: parseInt(Quickshell.env("PERFGUARD_CASE")) || 0
    }
  }
  IpcHandler {
    target: "perfguard"
    function open(tab: int, number: int): void { main.open(tab, number) } // `perfguard ui` brings the window forward
  }
}
