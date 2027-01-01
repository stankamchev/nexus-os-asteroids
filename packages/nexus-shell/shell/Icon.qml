import QtQuick

// Nerd Font glyph
Text {
  property int code
  text: String.fromCodePoint(code)
  color: Theme.amber
  font.family: "JetBrainsMono Nerd Font"
  font.pixelSize: 22
}
