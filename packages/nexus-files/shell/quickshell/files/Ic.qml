import QtQuick

Image { property string name; property string tone: ""; property int s: 22; width: s; height: s; sourceSize: Qt.size(s * 3, s * 3); source: name ? Qt.resolvedUrl("icons/" + name + tone + ".svg") : ""; smooth: true }
