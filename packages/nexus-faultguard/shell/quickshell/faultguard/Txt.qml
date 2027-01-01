import QtQuick

// Readouts. Names from processes and logs are never treated as markup.
Text {
  color: Theme.gold
  font { family: Theme.mono; pixelSize: 11 }
  textFormat: Text.PlainText
  elide: Text.ElideRight
}
