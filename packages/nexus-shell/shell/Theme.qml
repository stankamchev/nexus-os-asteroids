pragma Singleton
import QtQuick
import Quickshell

// Amber Noir HUD
Singleton {
  readonly property color amber: "#D99B4E"
  readonly property color dim: "#6E502B"
  readonly property color text: "#F0D5A0"
  readonly property color base: "#161718"
  readonly property color teal: "#2B3E42"
  readonly property color glass: "#C7161718"
  readonly property color sheet: "#F2161718"
  readonly property url wallpaper: Quickshell.env("NEXUS_WALLPAPER") || "file://" + (Quickshell.env("NEXUS_SHARE") || "/usr/share/nexus") + "/wallpaper.jpg"
  // Only the wallpaper that ships has a blurred copy; without one panels are plain glass.
  readonly property url wallpaperBlur: Quickshell.env("NEXUS_WALLPAPER") ? "" : "file://" + (Quickshell.env("NEXUS_SHARE") || "/usr/share/nexus") + "/wallpaper-blur.jpg"
  readonly property color warn: "#E0603A"
  readonly property string mono: "JetBrainsMono Nerd Font"
}
