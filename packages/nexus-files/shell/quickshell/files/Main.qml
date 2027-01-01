import QtQuick
import Quickshell
import Quickshell.Io

Item {
  id: root
  property var d: null                 // the folder on the screen
  property var tabs: [{ path: "", back: [], fwd: [] }]
  property int at: 0
  readonly property var tab: tabs[at]
  property var items: []
  property var picked: ({})            // path -> true
  property var clip: null              // { mode, paths }
  property var job: null               // { id, mode, done, total }
  property var toast: null             // { text, label, run }
  property var sizes: ({})
  property int fresh: 0                // counts up when sizes change
  property bool searching: false
  property int searchId: 0
  property bool searchBusy: false
  property string trouble: ""
  property bool stale: false
  readonly property var chosen: items.filter(i => picked[i.path])
  readonly property bool picking: chosen.length > 0
  readonly property bool trash: d !== null && d.trash
  readonly property bool grid: kept.cards
  property alias sheet: sheet
  property alias query: query
  signal quit()

  FileView {
    path: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/nexus/files.json"
    blockLoading: true; printErrors: false
    onAdapterUpdated: writeAdapter()
    JsonAdapter { id: kept; property bool cards: false; property bool hidden: false; property string by: "name"; property bool down: false }
  }

  // --- where we are ---
  function change(t) { const n = tabs.slice(); n[at] = Object.assign({}, tab, t); tabs = n }
  function go(path) { if (path === tab.path && !searching) return load(true); change(tab.path ? { path: path, back: tab.back.concat([{ path: tab.path, y: where() }]).slice(-50), fwd: [] } : { path: path }); leave(); load(false) }
  function goBack() { const b = tab.back; if (!b.length) return; const l = b[b.length - 1]; change({ path: l.path, back: b.slice(0, -1), fwd: tab.fwd.concat([{ path: tab.path, y: where() }]) }); leave(); load(false, l.y) }
  function goForward() { const f = tab.fwd; if (!f.length) return; const l = f[f.length - 1]; change({ path: l.path, fwd: f.slice(0, -1), back: tab.back.concat([{ path: tab.path, y: where() }]) }); leave(); load(false, l.y) }
  function leave() { picked = {}; if (toast && !toast.run) toast = null; if (searching) { searching = false; Link.ask("endsearch") } query.text = ""; query.focus = false }
  function flip() { kept.cards = !kept.cards }
  function view() { return grid ? cells : list }
  function where() { return view().contentY }
  function load(same, y) {
    const path = tab.path, mine = at
    Link.ask("list", { path: path, hidden: kept.hidden, by: kept.by, down: kept.down }, r => {
      if (path !== tab.path || mine !== at) return
      if (!r.ok) {
        if (same && r.code === "gone" && tab.path !== Link.home) { go(Link.home); say("That folder is gone."); return }
        trouble = r.error; d = { path: path, title: "", items: [], crumbs: [], trash: false, writable: false, parent: Link.home, root: false }; if (!searching) items = []; return
      }
      trouble = ""; const keep = same ? where() : (y || 0)
      d = r; if (searching) return
      items = r.items; const p = {}; for (const i of items) if (picked[i.path]) p[i.path] = true; picked = p
      const v = view(); v.forceLayout(); v.contentY = Math.max(-v.topMargin, Math.min(same || y !== undefined ? keep : -v.topMargin, v.contentHeight + v.bottomMargin - v.height))
    })
  }
  function addTab(path) { tabs = tabs.concat([{ path: path, back: [], fwd: [] }]); at = tabs.length - 1; leave(); load(false) }
  function dropTab(n) { if (tabs.length < 2) return; const t = tabs.filter((x, i) => i !== n); const now = n < at ? at - 1 : Math.min(at, t.length - 1); at = 0; tabs = t; at = now; leave(); load(false) }
  function pickTab(n) { at = n; leave(); load(false) }
  // The phone's back button: close what is open, else one step back.
  function back() {
    if (sheet.open) sheet.hide()
    else if (picking) picked = {}
    else if (searching) { leave(); load(true) }
    else if (tab.back.length) goBack()
    else if (d && !d.root && d.parent) go(d.parent)
    else Quickshell.execDetached(["nexus-ipc", "home"])
  }
  Component.onCompleted: start(Quickshell.env("NEXUS_FILES_OPEN") || "")
  property string first: ""
  function start(path) { first = path; if (Link.ready) go(path || Link.home) }
  Connections {
    target: Link
    function onReadyChanged() { if (Link.ready) { root.job = null; if (!root.tab.path) root.go(root.first || Link.home); else root.load(true) } }
    function onNews(m) {
      if (m.event === "size") { root.sizes[m.path] = m.size; if (!tick.running) tick.start() }
      else if (m.event === "changed" && m.path === root.tab.path) { root.stale = true; if (!later.running) later.start() }
      else if (m.event === "progress" && root.job && m.job === root.job.id) root.job = Object.assign({}, root.job, { done: m.done, total: m.total })
      else if (m.event === "found" && m.search === root.searchId && root.searching) root.items = root.items.concat(m.items)
    }
  }
  Timer { id: tick; interval: 200; onTriggered: root.fresh++ }
  Timer { id: later; interval: 350; onTriggered: if (root.view().moving || root.job) restart(); else if (root.stale) { root.stale = false; root.load(true) } }

  // --- words ---
  function bytes(i) { fresh; return i.dir ? (sizes[i.path] !== undefined ? sizes[i.path] : i.size) : i.size }
  function facts(i) {
    const a = []
    if (i.broken) a.push("broken link"); else if (i.dir) a.push(i.count < 0 ? "no access" : Theme.items(i.count))
    const n = bytes(i); if (n >= 0 && !i.broken) a.push(Theme.size(n))
    if (i.where && !grid) a.unshift(trash ? "from " + i.where : i.where)
    return a.join(" // ")
  }
  function short(i) { const a = i.dir && i.count >= 0 ? [Theme.items(i.count)] : []; const n = bytes(i); if (n >= 0) a.push(Theme.size(n)); return a.join(" // ") }
  function named(l) { return l.length === 1 ? "“" + l[0].name + "”" : Theme.items(l.length) }
  function total(l) { let n = 0; for (const i of l) { const b = bytes(i); if (b < 0) return ""; n += b } return " // " + Theme.size(n) }
  function say(text, label, run) { toast = { text: text, label: label || "", run: run || null }; fade.restart() }
  Timer { id: fade; interval: root.toast && root.toast.run ? 7000 : 3500; onTriggered: root.toast = null }
  function told(r) { if (!r.ok) { say(r.error); return false } if (r.failed) { say(r.failed + " could not be done: " + r.why); return false } return true }

  // --- doing ---
  function tapped(i) { if (picking) { toggle(i); return } if (trash) { toggle(i); return } if (i.broken) { say("This link points to something that is gone."); return } if (i.dir) go(i.path); else open(i) }
  function toggle(i) { const p = Object.assign({}, picked); if (p[i.path]) delete p[i.path]; else p[i.path] = true; picked = p; toast = null }
  function open(i) { Link.ask("open", { path: i.path }, r => { if (!r.ok) { say(r.error); return } if (r.unpack) askUnpack(i); else opened(r) }) }
  function askUnpack(i) { sheet.show({ title: "UNPACK “" + i.name + "”", text: "This puts what is inside into a new folder next to it. The archive itself stays.", yes: "Unpack", done: () => unpack(i) }) }
  function unpack(i) {
    if (job) { say("Please wait until the other work is done."); return }
    const id = Link.ask("unpack", { path: i.path }, r => { job = null; stale = false; if (!r.ok) { say(r.code === "stopped" ? "Stopped. Nothing half-finished was left behind." : r.error); load(true); return } load(true); say("Unpacked “" + i.name + "”.", "OPEN", () => go(r.path)) })
    job = { id: id, mode: "unpack", done: 0, total: 0 }
  }
  signal opened(var what)
  function take(mode) { clip = { mode: mode, paths: chosen.map(i => i.path), what: named(chosen) }; picked = {}; toast = null }
  function paste() {
    const c = clip, to = tab.path; if (job || !c) return
    clip = null
    const id = Link.ask("put", { mode: c.mode, paths: c.paths, to: to }, r => {
      job = null; stale = false; load(true)
      if (!r.ok) { say(r.code === "stopped" ? "Stopped. Nothing half-finished was left behind." : r.error); if (r.code !== "stopped") clip = c; return }
      say(r.skipped ? "Done, but " + r.skipped + " special files were left out." : (c.mode === "move" ? "Moved " : "Copied ") + c.what + ".")
    })
    job = { id: id, mode: c.mode, done: 0, total: 0 }
  }
  function bin() {
    const l = chosen, n = named(l); picked = {}
    Link.ask("trash", { paths: l.map(i => i.path) }, r => {
      load(true)
      if (!r.ok && r.code === "notrash") { sheet.show({ title: "DELETE " + n, text: "This storage has no trash. Deleting here is for ever.", yes: "Delete", warn: true, done: () => wipe(l) }); return }
      if (told(r)) say("Moved " + n + " to the trash.", "UNDO", () => Link.ask("restore", { paths: r.paths }, x => { if (told(x)) say("Put back."); load(true) }))
    })
  }
  function putBack() { const l = chosen, n = named(l); picked = {}; Link.ask("restore", { paths: l.map(i => i.path) }, r => { if (told(r)) say("Put back " + n + "."); load(true) }) }
  function wipe(l) { picked = {}; Link.ask("destroy", { paths: l.map(i => i.path) }, r => { if (told(r)) say("Deleted " + named(l) + "."); load(true) }) }
  function askWipe() { const l = chosen; sheet.show({ title: "DELETE " + named(l), text: "This deletes " + (l.length === 1 ? "it" : "them") + " for ever. It cannot be undone.", yes: "Delete", warn: true, done: () => wipe(l) }) }
  function askEmpty() { sheet.show({ title: "EMPTY THE TRASH", text: "This deletes " + Theme.items(items.length) + " for ever. It cannot be undone.", yes: "Delete all", warn: true, done: () => Link.ask("empty", {}, r => { if (told(r)) say("The trash is empty."); load(true) }) }) }
  function make(what) { const to = tab.path; sheet.show({ title: what === "folder" ? "NEW FOLDER" : "NEW FILE", field: what === "folder" ? "New folder" : "New file.txt", select: what === "folder" ? undefined : 8, yes: "Create", done: (name, end) => Link.ask(what, { path: to, name: name }, r => { end(r.ok ? "" : r.error); if (r.ok) load(true) }) }) }
  function rename() { const i = chosen[0], dot = i.dir ? -1 : i.name.lastIndexOf("."); sheet.show({ title: "RENAME", field: i.name, select: dot > 0 ? dot : undefined, yes: "Rename", done: (name, end) => name === i.name ? end("") : Link.ask("rename", { path: i.path, name: name }, r => { end(r.ok ? "" : r.error); if (r.ok) { picked = {}; if (searching) search(); else load(true) } }) }) }
  function info(path) {
    Link.ask("info", { path: path }, r => {
      if (!r.ok) { say(r.error); return }
      const rows = [["Kind", r.type], ["Place", r.where], ["Size", r.size < 0 ? "counting…" : Theme.size(r.size)], ["Changed", Theme.when(r.time)], ["Owner", r.owner], ["Rights", r.rights]]; if (r.target) rows.push(["Points to", r.target])
      const draw = () => { sheet.q = { title: r.name, rows: rows.map(x => ({ flat: true, label: x[0], note: x[1] })) } }
      sheet.show({ title: r.name, rows: [] }); draw()
      if (r.size < 0) { const q = sheet.q; Link.ask("size", { paths: [path] }, s => { if (sheet.open && sheet.q === q) { rows[2][1] = s.ok ? Theme.size(s.size) : "unknown"; draw() } }) }
    })
  }
  function search() {
    const w = query.text.trim(); items = []; picked = {}; searchBusy = w !== ""
    if (!w) { searchId = 0; Link.ask("endsearch"); return }
    const id = searchId = Link.ask("search", { path: tab.path === "trash:" ? Link.home : tab.path, words: w, hidden: kept.hidden }, r => { if (id !== searchId) return; searchBusy = false; if (!r.ok && r.code !== "stopped") say(r.error); if (r.more) say("Showing the first 300.") })
  }
  function startSearch() { leave(); searching = true; items = []; searchId = 0; query.forceActiveFocus() }
  function sortBy(by) { if (kept.by === by) kept.down = !kept.down; else { kept.by = by; kept.down = by === "size" || by === "date" } load(false) }
  function leaveApp() { if (job && !(toast && toast.sure)) { say("Still working. Press close again to stop it."); toast = Object.assign({ sure: true }, toast); return } quit() }

  // --- menus ---
  function menuPlaces() {
    Link.ask("places", {}, r => { if (r.ok) sheet.show({ title: Theme.size(r.free) + " FREE OF " + Theme.size(r.total), rows: r.places.map(p => ({ icon: p.kind, label: p.name, mark: p.path === tab.path, run: () => go(p.path) })) }) })
  }
  function menuMore() {
    const rows = trash ? [{ icon: "check", label: "Select all", on: items.length > 0, run: pickAll }, { icon: "trash", label: "Empty the trash", warn: true, on: items.length > 0, run: askEmpty }]
      : [{ icon: "search", label: "Search here", run: startSearch }, { icon: "newfolder", label: "New folder", on: d.writable, run: () => make("folder") }, { icon: "file", label: "New file", on: d.writable, run: () => make("file") },
         { icon: "check", label: "Select all", on: items.length > 0, run: pickAll }, { icon: "info", label: "About this folder", run: () => info(tab.path) }, { icon: "trash", label: "Trash", run: () => go("trash:") }]
    sheet.show({ title: d.title.toUpperCase(), rows: rows })
  }
  function pickAll() { const p = {}; for (const i of items) p[i.path] = true; picked = p }
  function menuView() {
    const arrow = by => kept.by === by ? (by === "name" || by === "type" ? (kept.down ? "Z to A" : "A to Z") : by === "size" ? (kept.down ? "biggest first" : "smallest first") : (kept.down ? "newest first" : "oldest first")) : ""
    sheet.show({ title: "SORT AND SHOW", rows: [["name", "Name"], ["date", "Date"], ["size", "Size"], ["type", "Kind"]].map(x => ({ icon: kept.by === x[0] ? (kept.down ? "down" : "up") : "", label: x[1], note: arrow(x[0]), run: () => sortBy(x[0]) })).concat([{ icon: "file", label: "Show hidden files", mark: kept.hidden, run: () => { kept.hidden = !kept.hidden; load(true) } }]) })
  }
  function menuTabs() { sheet.show({ title: "OPEN FOLDERS", rows: tabs.map((t, n) => ({ icon: t.path === "trash:" ? "trash" : t.path === Link.home ? "home" : "folder", label: t.path === "trash:" ? "Trash" : t.path === Link.home ? "Home" : decodeURIComponent2(t.path.split("/").pop()) || "Phone storage", mark: n === at && tabs.length < 2, note: n === at ? "here" : "", run: () => pickTab(n), drop: tabs.length > 1 ? () => dropTab(n) : undefined })).concat([{ icon: "plus", label: "Open another", run: () => addTab(Link.home) }]) }) }
  function decodeURIComponent2(s) { try { return decodeURIComponent(s) } catch (e) { return s } }
  function menuPicked() {
    const one = chosen.length === 1 ? chosen[0] : null
    sheet.show({ title: named(chosen), rows: [{ icon: "check", label: "Select all", run: pickAll }].concat(one && one.dir ? [{ icon: "plus", label: "Open beside this one", run: () => addTab(one.path) }] : []).concat(one && searching ? [{ icon: "folder", label: "Show where it is", run: () => go(one.path.replace(/\/[^\/]*$/, "") || "/") }] : []).concat(one ? [{ icon: "info", label: "About", run: () => info(one.path) }] : []) })
  }

  Rectangle { anchors.fill: parent; color: Theme.base }
  Shortcut { sequences: ["Escape", "Back"]; onActivated: root.back() }

  // --- top ---
  Item {
    id: top
    width: parent.width; height: 60
    Tap { x: 2; anchors.verticalCenter: parent.verticalCenter; icon: "panel"; onTapped: root.menuPlaces() }
    Rectangle {
      x: 48; width: parent.width - 48 - 92; height: 42; anchors.verticalCenter: parent.verticalCenter; radius: 9; color: bar.pressed ? "#3d3e40" : Theme.raised; border { width: root.grid ? 1 : 0; color: "#64502f" }
      MouseArea { id: bar; anchors.fill: parent; enabled: !root.searching; onClicked: root.startSearch() }
      Ic { id: mark; x: 12; anchors.verticalCenter: parent.verticalCenter; s: 20; tone: "-w"; name: root.searching ? "search" : !root.d || root.d.root ? "home" : root.trash ? "trash" : "folder" }
      Txt { visible: !root.searching; x: 42; width: parent.width - 84; anchors.verticalCenter: parent.verticalCenter; text: root.d ? root.d.title : ""; elide: Text.ElideMiddle; font { family: Theme.sans; pixelSize: 16; weight: Font.Bold } }
      TextInput {
        id: query
        visible: root.searching; x: 42; width: parent.width - 84; height: parent.height; verticalAlignment: TextInput.AlignVCenter; clip: true; color: Theme.text; selectionColor: "#8a6430"; inputMethodHints: Qt.ImhNoPredictiveText; font { family: Theme.sans; pixelSize: 16 }
        onTextEdited: typed.restart(); onAccepted: { typed.stop(); root.search(); focus = false }
        Txt { visible: query.text === ""; anchors.verticalCenter: parent.verticalCenter; width: parent.width; text: "Search in " + (root.d && !root.trash ? root.d.title : "Home"); color: Theme.soft; font { family: Theme.sans; pixelSize: 16 } }
      }
      Timer { id: typed; interval: 260; onTriggered: root.search() }
      Tap { anchors { right: parent.right; rightMargin: -2; verticalCenter: parent.verticalCenter } icon: root.searching ? "close" : "dots"; s: root.searching ? 17 : 20; onTapped: { if (root.searching) { root.leave(); root.load(true) } else if (root.d) root.menuMore() } }
    }
    Tap { anchors { right: shut.left; verticalCenter: parent.verticalCenter } icon: root.grid ? "foldersearch" : "newfolder"; s: root.grid ? 22 : 21; on: !root.searching && (root.grid || (root.d !== null && root.d.writable)); onTapped: root.grid ? root.startSearch() : root.make("folder") }
    Item {
      id: shut
      anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter } width: 42; height: 46
      Rectangle { anchors.centerIn: parent; width: 26; height: 26; radius: 13; color: sm.pressed ? "#55565a" : "#3a3b3e"; Ic { anchors.centerIn: parent; s: 14; name: "close"; tone: "-w" } }
      MouseArea { id: sm; anchors.fill: parent; onClicked: root.leaveApp() }
    }
  }

  // --- where, as words that can be tapped ---
  Item {
    id: path
    // Cards at home need no path: the name at the top says it. Deeper down it is the way back.
    readonly property bool shown: !root.grid || root.searching || (root.d !== null && !root.d.root)
    anchors { top: top.bottom; left: parent.left; right: parent.right; leftMargin: shown && !root.grid ? 8 : 0; rightMargin: shown && !root.grid ? 8 : 0 } height: shown ? 36 : 1
    Flickable {
      id: trail
      visible: path.shown
      anchors { fill: parent; leftMargin: root.grid ? 16 : 8; rightMargin: root.grid ? 16 : 8 } clip: true; contentWidth: words.width; flickableDirection: Flickable.HorizontalFlick; boundsBehavior: Flickable.StopAtBounds
      onContentWidthChanged: contentX = Math.max(0, contentWidth - width)
      Row {
        id: words
        height: trail.height
        Repeater {
          model: root.searching ? [{ t: root.query.text.trim() === "" ? "[ SEARCH // TYPE A NAME ]" : "[ FOUND // " + (root.searchBusy ? root.items.length + "… ]" : Theme.items(root.items.length).toUpperCase() + " ]") }]
            : !root.d ? [] : [{ t: "[ ARCHIVE" }].concat(root.d.crumbs.map((c, i) => ({ t: " // " + (c.path === Link.home ? "ROOT" : c.name.toUpperCase()), p: c.path }))).concat([{ t: " // " + Theme.items(root.items.length).toUpperCase() + " ]" }])
          Txt { required property var modelData; height: trail.height; verticalAlignment: Text.AlignVCenter; elide: Text.ElideNone; text: modelData.t; color: cm.pressed ? Theme.text : Theme.amber; font { pixelSize: 12; letterSpacing: 0.3 } MouseArea { id: cm; anchors.fill: parent; enabled: !!parent.modelData.p && parent.modelData.p !== root.tab.path; onClicked: root.go(parent.modelData.p) } }
        }
      }
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
  }

  // --- what is in it ---
  Item {
    id: body
    anchors { top: path.bottom; left: parent.left; right: parent.right; leftMargin: 8; rightMargin: 8; bottom: foot.top } clip: true
    ListView {
      id: list
      anchors.fill: parent; visible: !root.grid; model: root.grid ? [] : root.items; bottomMargin: pill.visible ? 62 : 8; cacheBuffer: 600; reuseItems: true; boundsBehavior: Flickable.DragOverBounds
      delegate: Entry { required property var modelData; required property int index; width: ListView.view.width; it: modelData; number: index + 1; chosen: !!root.picked[modelData.path]; facts: root.facts(modelData); onTapped: root.tapped(modelData); onHeld: root.toggle(modelData) }
    }
    GridView {
      id: cells
      anchors { fill: parent; leftMargin: 5.5; rightMargin: 5.5 } visible: root.grid; model: root.grid ? root.items : []; cellWidth: width / 2; cellHeight: 152; topMargin: 14; bottomMargin: pill.visible ? 62 : 8; cacheBuffer: 400; reuseItems: true; boundsBehavior: Flickable.DragOverBounds
      delegate: Cell { required property var modelData; width: GridView.view.cellWidth; height: GridView.view.cellHeight; it: modelData; chosen: !!root.picked[modelData.path]; facts: root.short(modelData).replace(" // ", "  //  "); onTapped: root.tapped(modelData); onHeld: root.toggle(modelData) }
    }
    Rectangle { // how far down we are
      readonly property var v: root.view()
      visible: v.contentHeight > v.height * 1.5; anchors.right: parent.right; width: 3; radius: 2; color: Theme.amber; opacity: v.moving ? 0.8 : 0; Behavior on opacity { NumberAnimation { duration: 300 } }
      height: Math.max(30, v.height * v.visibleArea.heightRatio); y: v.visibleArea.yPosition * v.height
    }
    Txt {
      anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 90 } width: parent.width - 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: Theme.soft; font.pixelSize: 13
      visible: text !== ""; text: root.trouble && !root.searching ? root.trouble : root.items.length || !root.d ? "" : root.searching ? (root.query.text.trim() === "" ? "" : root.searchBusy || typed.running ? "Looking…" : "Nothing with that name.") : root.trash ? "The trash is empty." : "This folder is empty."
    }
  }

  // --- what just happened, or what is chosen ---
  Rectangle {
    id: pill
    readonly property bool button: root.job !== null || (root.toast ? root.toast.label !== "" : root.clip !== null && !root.picking)
    visible: words2.text !== ""
    anchors { right: parent.right; rightMargin: 8; bottom: foot.top; bottomMargin: 8 }
    width: Math.min(parent.width - 16, words2.implicitWidth + tag.room + 28 + (button ? act.width + 8 : 0) + (root.clip && !root.toast && !root.job && !root.picking ? 34 : 0)); height: 40; radius: 14; color: Theme.raised; clip: true
    Rectangle { visible: root.job !== null; height: parent.height; radius: 14; width: root.job && root.job.total ? parent.width * Math.min(1, root.job.done / root.job.total) : 0; color: "#6E502B" }
    Txt { id: tag; x: 14; anchors.verticalCenter: parent.verticalCenter; color: root.grid ? Theme.amber : Theme.text; elide: Text.ElideNone; font { family: Theme.sans; pixelSize: 14 } readonly property real room: text ? implicitWidth + 4 : 0; text: root.job || root.toast ? "" : root.picking ? "[SELECTED]" : root.clip ? (root.clip.mode === "move" ? "[MOVE]" : "[COPY]") : "" }
    Txt {
      id: words2
      x: 14 + tag.room; anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, pill.parent.width - 44 - tag.room - (pill.button ? act.width + 8 : 0) - (drop.visible ? 34 : 0)); font { family: Theme.sans; pixelSize: 14 } elide: Text.ElideMiddle
      text: root.job ? ({ move: "Moving", copy: "Copying", unpack: "Unpacking" })[root.job.mode] + (root.job.total ? " // " + Math.floor(100 * root.job.done / root.job.total) + "% of " + Theme.size(root.job.total) : "…")
        : root.toast ? root.toast.text : root.picking ? root.named(root.chosen) + (root.chosen.length === 1 && root.chosen[0].dir && root.chosen[0].count >= 0 ? " // " + Theme.items(root.chosen[0].count) : "") + root.total(root.chosen)
        : root.clip ? root.clip.what : ""
    }
    Rectangle {
      id: act
      visible: pill.button; anchors { right: parent.right; rightMargin: 6 + (drop.visible ? 34 : 0); verticalCenter: parent.verticalCenter } width: al.implicitWidth + 24; height: 30; radius: 9; color: Theme.amber; opacity: !enabled ? 0.4 : am.pressed ? 0.7 : 1
      enabled: root.job !== null || root.toast !== null || (root.d !== null && root.d.writable && !root.searching)
      Txt { id: al; anchors.centerIn: parent; text: root.job ? "STOP" : root.toast ? root.toast.label : "PUT HERE"; color: "#1a1408"; font { pixelSize: 12; weight: Font.Bold } }
      MouseArea { id: am; anchors.fill: parent; anchors.margins: -5; onClicked: { if (root.job) Link.ask("stop"); else if (root.toast) { const f = root.toast.run; root.toast = null; if (f) f() } else root.paste() } }
    }
    Tap { id: drop; visible: root.clip !== null && !root.toast && !root.job && !root.picking; width: 36; height: 40; anchors { right: parent.right; rightMargin: 2 } icon: "close"; s: 14; onTapped: root.clip = null }
  }

  // --- bottom ---
  Item {
    id: foot
    anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 50
    Rectangle { visible: root.grid; width: parent.width; height: 1; color: Theme.line }
    Row {
      visible: !root.picking; x: 4; anchors.verticalCenter: parent.verticalCenter
      Tap { icon: "back"; on: root.tab.back.length > 0; onTapped: root.goBack() }
      Tap { icon: "forward"; on: root.tab.fwd.length > 0; onTapped: root.goForward() }
    }
    Row {
      visible: !root.picking; anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter }
      Item {
        width: 46; height: 46
        Rectangle { anchors.centerIn: parent; width: 19; height: 19; radius: 5; color: "transparent"; border { color: Theme.text; width: 2 } Txt { anchors.centerIn: parent; text: root.tabs.length; font { pixelSize: 11; weight: Font.Bold } } }
        MouseArea { anchors.fill: parent; onClicked: root.menuTabs() }
      }
      Tap { icon: root.grid ? "grid" : "list"; s: 20; onTapped: root.flip() }
      Rectangle { width: 1; height: 26; color: "#55565a"; anchors.verticalCenter: parent.verticalCenter }
      Tap { width: 38; icon: "down"; s: 15; on: !root.searching && !root.trash; onTapped: root.menuView() }
    }
    Row {
      id: deeds
      visible: root.picking; anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4
      readonly property var keys: root.trash ? [["restore", "Put back", () => root.putBack()], ["trash", "Delete", () => root.askWipe()], ["check", "All", () => root.pickAll()], ["close", "Cancel", () => root.picked = {}]]
        : [["copy", "Copy", () => root.take("copy")], ["move", "Move", () => root.take("move")], ["rename", "Rename", () => root.rename()], ["trash", "Trash", () => root.bin()], ["dots", "More", () => root.menuPicked()], ["close", "Cancel", () => root.picked = {}]]
      Repeater { model: deeds.keys; Tap { required property var modelData; width: deeds.width / deeds.keys.length; height: 50; icon: modelData[0]; tone: modelData[0] === "close" || modelData[0] === "dots" ? "-w" : ""; label: modelData[1]; s: 19; on: modelData[0] !== "rename" || root.chosen.length === 1; onTapped: modelData[2]() } }
    }
  }
  Sheet { id: sheet; anchors.fill: parent }
}
