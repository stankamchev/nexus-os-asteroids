import QtQuick
import Quickshell.Io
import "treemap.js" as Treemap

Item {
  id: root
  property bool live: false
  signal openCase(int n)
  readonly property var s: Link.snap
  property var tiles: []       // one per slot: {x, y, w, h, item} or null
  property var slots: ({})     // group key -> slot, so that a tile keeps its place in the scene
  property string picked: ""
  property string note: ""
  property bool list: false
  readonly property var groups: s ? s.groups : []
  readonly property var target: groups.find(g => g.key === picked) || (s && s.culprit ? groups.find(g => g.key === s.culprit.key) : null) || groups[0] || null
  onSChanged: if (live) arrange()
  onLiveChanged: if (live) { settled = 0; arrange() }
  onWidthChanged: arrange()

  property var drawn: ({})
  property double settled: 0
  function arrange() {
    if (!s || field.width < 10 || field.height < 10) return
    const rest = s.rest, all = groups.map(g => g)
    if (rest.groups) all.push({ key: "+rest", name: "+" + rest.groups + " CALM UNITS", unit: "", pids: rest.pids, rss: Math.min(900, rest.rss), impact: 0, level: "OK", cpu: 0, wake: 0, io: 0, critical: true })
    const items = Treemap.weigh(all)
    // Moving the tiles is the dearest thing this window does, so they move at once and only for a reason.
    const now = {}
    for (const i of items) now[i.group.key] = i.value
    const still = drawn.w === field.width && drawn.h === field.height
    const suspect = s.culprit && now[s.culprit.key] !== undefined && drawn.v && drawn.v[s.culprit.key] === undefined
    const same = still && !suspect && !Treemap.stale(drawn.v, now, Date.now() - settled)
    const byKey = {}
    for (const i of items) byKey[i.group.key] = i
    if (same) { tiles = tiles.map(t => t ? Object.assign({}, t, { item: byKey[t.item.group.key] || t.item }) : null); return }
    settled = Date.now()
    drawn = { w: field.width, h: field.height, v: now }
    const old = slots, next = {}, used = new Set()
    for (const k in now) if (old[k] !== undefined) { next[k] = old[k]; used.add(old[k]) }
    let free = 0
    for (const k in now) if (next[k] === undefined) { while (used.has(free)) free++; next[k] = free; used.add(free) }
    const out = new Array(32).fill(null)
    for (const t of Treemap.layout(items, field.width, field.height)) out[next[t.item.group.key]] = t
    slots = next; tiles = out
  }
  function say(t) { note = t; calm.restart() }
  Timer { id: calm; interval: 5000; onTriggered: root.note = "" }

  Rectangle {
    id: ticker
    width: parent.width; height: visible ? 24 : 0
    visible: root.s !== null && root.s.culprit !== null
    color: "#40D99B4E"; border.width: 1; border.color: Theme.amber
    Head { anchors { verticalCenter: parent.verticalCenter; left: parent.left; leftMargin: 8 } width: parent.width - 16; font.pixelSize: 12; color: Theme.gold
      text: ticker.visible ? "! DRIFT DETECTED // CULPRIT LOCKED: " + root.s.culprit.name : "" }
    onHeightChanged: root.arrange()
  }
  Panel {
    id: frame
    anchors { top: ticker.bottom; topMargin: ticker.visible ? 7 : 0; left: parent.left; right: parent.right; bottom: idle.top; bottomMargin: 7 }
    title: "PROCESS TOPOLOGY // " + (root.s ? root.s.processes : "-") + " LIVE"
    Head { anchors { right: parent.right; rightMargin: 12 } y: 6; text: root.list ? "[ MAP ]" : "[ RAW LIST ]"; color: Theme.amber
      MouseArea { anchors { fill: parent; margins: -10 } onClicked: root.list = !root.list } }
    Item {
      id: field
      visible: !root.list
      anchors { fill: parent; margins: 6; topMargin: 32 }
      onHeightChanged: root.arrange()
      Repeater {
        model: 32
        Item {
          id: tile
          required property int index
          readonly property var t: root.tiles[index] || null
          readonly property var g: t ? t.item.group : null
          readonly property bool hot: g !== null && g.level !== "OK"
          readonly property bool high: g !== null && g.level === "IMPACT: HIGH"
          readonly property bool aimed: g !== null && root.target !== null && g.key === root.target.key
          visible: t !== null
          z: aimed ? 2 : 0
          x: t ? t.x : 0; y: t ? t.y : 0; width: t ? t.w : 0; height: t ? t.h : 0
          Rectangle {
            anchors { fill: parent; margins: 1.5 }
            clip: true
            color: tile.high ? "#a8D99B4E" : tile.hot ? "#6bD99B4E" : tile.g && tile.g.asleep ? "#80151b1d" : tile.index % 2 ? "#e0263639" : "#e02B3E42"
            border.width: 1; border.color: tile.hot ? Theme.gold : "#607F9A9C"
            Repeater { model: tile.high ? Math.floor(tile.height / 5) : 0; Rectangle { required property int index; y: index * 5; width: tile.width; height: 1; color: "#30000000" } }
            Head {
              id: name
              x: 5; y: 4; width: parent.width - 8; visible: tile.width > 34 && tile.height > 17
              text: tile.g ? tile.g.name : ""; font.pixelSize: tile.width > 120 && tile.height > 60 ? 15 : tile.width > 64 ? 12 : 10
              color: tile.high ? "#1a1408" : Theme.gold
              wrapMode: tile.height > 44 ? Text.WrapAnywhere : Text.NoWrap; maximumLineCount: 2
            }
            Txt {
              anchors { left: parent.left; leftMargin: 5; bottom: parent.bottom; bottomMargin: 3 }
              width: parent.width - 8; visible: tile.width > 46 && tile.height > name.height + 22
              text: !tile.g ? "" : tile.hot ? tile.g.cpu + "% \u00b7 " + tile.g.wake + "/s" : tile.g.asleep ? "ASLEEP" : tile.g.rss + " MB"
              font.pixelSize: 10; color: tile.high ? "#1a1408" : Theme.mist
            }
          }
          MouseArea { anchors.fill: parent; onClicked: if (tile.g && tile.g.key !== "+rest") { root.picked = tile.g.key; reticle.snap() } else root.list = true }
        }
      }
      Item { // optical reticle
        id: reticle
        readonly property var t: root.target ? (root.tiles[root.slots[root.target.key]] || null) : null
        function snap() { jump.restart() }
        visible: t !== null
        x: t ? t.x : 0; y: t ? t.y : 0; width: t ? t.w : 0; height: t ? t.h : 0; z: 5
        NumberAnimation { id: jump; target: reticle; property: "scale"; from: 1.35; to: 1; duration: 200; easing.type: Easing.OutCubic }
        Repeater {
          model: 4
          Item {
            required property int index
            readonly property real arm: Math.min(16, reticle.width / 3, reticle.height / 3)
            x: index % 2 ? reticle.width - arm : 0; y: index > 1 ? reticle.height - arm : 0; width: arm; height: arm
            Rectangle { y: index > 1 ? parent.arm - 2 : 0; width: parent.arm; height: 2; color: "#FFE2AE" }
            Rectangle { x: index % 2 ? parent.arm - 2 : 0; width: 2; height: parent.arm; color: "#FFE2AE" }
          }
        }
      }
    }
    Loader { anchors { fill: parent; margins: 6; topMargin: 32 } active: root.list; visible: active; sourceComponent: RawList { live: root.live; onPicked: k => { const g = root.groups.find(x => x.pid === k); if (g) { root.picked = g.key; root.list = false } } } }
  }
  Panel { // runs, but nobody uses it
    id: idle
    readonly property var u: root.s && root.s.unused && root.s.unused.length ? root.s.unused[0] : null
    property string sure: ""
    property string result: ""
    property bool failed: false
    property string fine: "" // the one just accepted, until the message goes
    readonly property bool shown: u !== null || result !== "" || closer.running
    anchors { left: parent.left; right: parent.right; bottom: dock.top; bottomMargin: shown ? 7 : 0 }
    height: shown ? 104 : 0; visible: shown
    onHeightChanged: root.arrange()
    Column {
      x: 12; y: 8; width: parent.width - 24; spacing: 3
      Head { width: parent.width; font.pixelSize: 13; color: Theme.amber; text: idle.result ? (idle.fine ? "OKAY" : idle.failed ? "NOT CLOSED" : "CLOSED") : idle.u ? "NOT IN USE // " + idle.u.name + (root.s.unused.length > 1 ? "  +" + (root.s.unused.length - 1) : "") : "" }
      Txt { width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; font.pixelSize: 10; text: idle.result || (idle.u ? idle.u.why : "") }
    }
    Key {
      id: stop
      visible: idle.u !== null && idle.u.stop && idle.result === ""
      anchors { left: parent.left; leftMargin: 12; bottom: parent.bottom; bottomMargin: 9 } width: (idle.width - 33) / 2; height: 36; on: !closer.running; primary: idle.sure !== ""
      label: closer.running ? "CLOSING" : idle.u && idle.sure === idle.u.key ? "[ SURE? ]" : "[ STOP ]"
      onTapped: {
        if (idle.sure !== idle.u.key) { idle.sure = idle.u.key; doubt.restart(); return }
        idle.sure = ""; closer.command = ["perfguard", "stop", idle.u.key]; closer.running = true
      }
    }
    Key {
      visible: !closer.running && (idle.fine !== "" || (idle.u !== null && idle.result === ""))
      anchors { right: parent.right; rightMargin: 12; bottom: parent.bottom; bottomMargin: 9 } width: (idle.width - 33) / 2; height: 36
      label: idle.fine ? "[ UNDO ]" : "[ IT'S FINE ]"
      onTapped: {
        const undo = idle.fine !== "", name = undo ? idle.fine : idle.u.name
        Link.ask("set_fine", { name: name, fine: !undo }, (r, e) => {
          idle.fine = undo || e ? "" : name
          idle.failed = !!e
          idle.result = e || (undo ? "" : "I won't mention " + name + " here again.")
          told.restart()
        })
      }
    }
    Timer { id: doubt; interval: 4000; onTriggered: idle.sure = "" }
    Timer { id: told; interval: 6000; onTriggered: idle.result = idle.fine = "" }
    Process {
      id: closer
      stdout: StdioCollector { id: good }
      stderr: StdioCollector { id: bad }
      onExited: code => { idle.fine = ""; idle.failed = code !== 0; idle.result = (good.text || bad.text).trim(); told.restart() }
    }
  }
  Panel {
    id: dock
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
    height: 112; lit: root.target !== null && root.target.level !== "OK"
    readonly property var g: root.target
    Column {
      x: 12; y: 9; width: parent.width - 24; spacing: 3
      Head { width: parent.width; text: dock.g ? "LOCKED: " + (dock.g.key === "kernel" ? "KERNEL" : "PID " + dock.g.pid) + " // " + dock.g.name : "NO TARGET"; font.pixelSize: 14; color: Theme.amber }
      Txt { width: parent.width; text: root.note || (dock.g ? (dock.g.psi !== null && dock.g.psi !== undefined ? "PSI " + dock.g.psi.toFixed(1) + "% // " : "") + "IO " + dock.g.io + " MB/s // " + dock.g.wake + " WAKE/s" : ""); color: root.note ? Theme.alarm : Theme.gold }
      Txt { width: parent.width; color: Theme.mist; font.pixelSize: 10; text: dock.g ? dock.g.cpu + "% CPU \u00b7 " + dock.g.gpu + "% GPU \u00b7 " + dock.g.rss + " MB \u00b7 " + dock.g.pids + (dock.g.pids === 1 ? " process" : " processes") + " \u00b7 " + dock.g.level : "" }
    }
    Row {
      anchors { bottom: parent.bottom; bottomMargin: 9 } x: 12; spacing: 9
      Key {
        width: (dock.width - 33) * 0.42; height: 38; on: dock.g !== null && !dock.g.critical
        label: !dock.g || dock.g.critical ? "[ PROTECTED ]" : dock.g.throttled ? "[ UNDO ]" : "[ THROTTLE ]"
        onTapped: {
          const g = dock.g
          if (g.throttled) Link.ask("unthrottle_target", { pid: g.pid }, (r, e) => root.say(e || g.name + " runs normally again"))
          else Link.ask("throttle_target", { pid: g.pid, start: g.start }, (r, e) => root.say(e || g.name + " slowed for " + r.minutes + " min"))
        }
      }
      Key {
        id: extract
        property bool busy: false
        width: (dock.width - 33) * 0.58; height: 38; primary: true; on: dock.g !== null && !busy
        label: busy ? "WRITING..." : "[ EXTRACT REPORT \u2192 ]"
        onTapped: { busy = true; Link.ask("generate_report", { key: dock.g.key }, (r, e) => { extract.busy = false; if (r) root.openCase(r.case); else root.say(e) }) }
      }
    }
  }
}
