import QtQuick
import Quickshell.Services.Pipewire

// How loud it is at the microphone, 0 to 1. This opens the microphone: load it only while listening.
Item {
  readonly property real level: Math.min(1, Math.sqrt(Math.max(0, peak.peak)) * 1.3) // speech is near 0.1
  PwNodePeakMonitor { id: peak; node: Sys.source }
}
