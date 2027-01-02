import QtQuick
import Quickshell
import Quickshell.Io

// What another program tells in /run/FOLDER/NAME as JSON, or null while there is no such file.
// Followed by events only. The folder may come later than the shell, or come back anew.
Scope {
  id: root
  property string folder
  property string name
  property var value: null
  readonly property string at: (Quickshell.env("NEXUS_RUN") || "/run") + "/" + folder
  FileView {
    path: root.at; preload: false; watchChanges: true; printErrors: false
    onFileChanged: { file.path = ""; file.path = root.at + "/" + root.name }
  }
  FileView {
    id: file
    path: root.at + "/" + root.name
    watchChanges: true; printErrors: false
    onFileChanged: reload()
    onLoaded: { let v = null; try { v = JSON.parse(text()) } catch (e) {} root.value = v }
    onLoadFailed: root.value = null
  }
}
