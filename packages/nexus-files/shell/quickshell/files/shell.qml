//@ pragma AppId nexus-files
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

ShellRoot {
  settings.watchFiles: false
  FloatingWindow {
    title: "Files"
    color: Theme.base
    implicitWidth: 405; implicitHeight: 819
    onVisibleChanged: if (!visible) Qt.quit()
    Main {
      id: main
      anchors.fill: parent
      onQuit: Qt.quit()
      // Each app has a screen of its own, as when it is started from the menu.
      onOpened: what => { if (Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE")) Hyprland.dispatch("hl.dsp.focus({ workspace = 'emptynm' })"); Link.ask("launch", what) }
    }
  }
  IpcHandler {
    target: "files"
    function open(path: string): void { if (path) main.addTab(path) } // `nexus-files FOLDER` while the app is open
  }
}
