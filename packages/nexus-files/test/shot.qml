// Uses the whole app without a screen: every step acts like a finger would, checks the outcome and takes a picture.
import QtQuick
import Quickshell

ShellRoot {
  id: t
  property int n: 0
  property string bad: ""
  function item(name) { const i = main.items.find(x => x.name === name); if (!i) throw new Error("no " + name + " in " + main.items.map(x => x.name)); return i }
  function names() { return main.items.map(i => i.name) }
  function need(ok, why) { if (!ok) throw new Error(why + " | " + names().join(",") + " | " + JSON.stringify(main.toast)) }
  readonly property var steps: [
    ["home", () => {}, () => need(main.items.length === 8 && main.d.root && !main.grid, "home")],
    ["chosen", () => main.toggle(item("Pictures")), () => need(main.picking && main.chosen.length === 1, "chosen")],
    ["boxes", () => keys.grid(), () => need(main.grid && main.picking, "boxes")],
    ["list", () => keys.grid(), () => need(!main.grid && main.picking, "list")],
    ["about", () => { main.info(main.chosen[0].path) }, () => need(main.sheet.open, "about")],
    ["folder", () => { main.back(); main.back(); main.go(item("Documents").path) }, () => need(main.items.length === 43 && !main.picking, "folder")],
    ["back", () => main.back(), () => need(main.d.root && main.tab.fwd.length === 1, "back")],
    ["newfolder", () => main.make("folder"), () => need(main.sheet.open, "asks a name")],
    ["taken", () => { main.sheet.q.done("Work", w => main.sheet.trouble = w) }, () => need(main.sheet.trouble !== "", "name is taken")],
    ["made", () => { main.sheet.q.done("Archive 2026", w => { if (!w) main.sheet.hide() }) }, () => need(names().includes("Archive 2026") && !main.sheet.open, "made")],
    ["copy", () => { main.toggle(item("messages.json")); main.take("copy"); main.go(item("Archive 2026").path) }, () => need(main.clip && main.items.length === 0, "clip")],
    ["put", () => main.paste(), () => need(names().includes("messages.json") && !main.clip && !main.job, "pasted")],
    ["rename", () => { main.toggle(item("messages.json")); main.rename() }, () => need(main.sheet.open, "rename")],
    ["renamed", () => main.sheet.q.done("old.json", w => { if (!w) main.sheet.hide() }), () => need(names().join() === "old.json", "renamed")],
    ["trashed", () => { main.toggle(item("old.json")); main.bin() }, () => need(!main.items.length && main.toast.label === "UNDO", "trashed")],
    ["undone", () => main.toast.run(), () => need(names().join() === "old.json", "undo")],
    ["trash", () => { main.toggle(item("old.json")); main.bin(); wait.start() }, () => need(main.trash && main.items.length === 1, "trash")],
    ["wipe", () => { main.toggle(main.items[0]); main.askWipe() }, () => need(main.sheet.open && main.items.length === 1, "asks first")],
    ["wiped", () => main.sheet.accept(), () => need(!main.items.length, "wiped")],
    ["search", () => { main.go(Link.home); main.startSearch(); main.query.text = "letter 1"; main.search() }, () => need(main.items.length === 14 && !main.searchBusy, "search")],
    ["grid", () => { main.back(); main.go(Link.home + "/Pictures"); keys.grid() }, () => need(main.grid && main.items.length > 1, "grid")],
    ["places", () => { keys.grid(); main.menuPlaces() }, () => need(main.sheet.open && !main.grid, "places")],
    ["menu", () => { main.back(); main.menuMore() }, () => need(main.sheet.open, "menu")],
    ["sort", () => { main.back(); main.menuView() }, () => need(main.sheet.open, "sort")],
    ["tabs", () => { main.back(); main.addTab(Link.home); main.menuTabs() }, () => need(main.tabs.length === 2 && main.d.root, "tabs")],
    ["droptab", () => { main.back(); main.dropTab(1) }, () => need(main.tabs.length === 1 && main.d.title === "Pictures", "drop tab")],
    ["unpack", () => { main.back(); main.go(Link.home + "/Downloads"); later.start() }, () => need(main.sheet.open && main.sheet.q.yes === "Unpack", "asks to unpack")],
    ["unpacked", () => main.sheet.accept(), () => need(names().includes("setup") && main.toast.label === "OPEN", "unpacked")],
    ["gone", () => main.go(Link.home + "/nowhere"), () => need(main.trouble !== "", "gone")]
  ]
  QtObject { id: keys; function grid() { main.flip() } }
  Timer { id: later; interval: 300; onTriggered: main.tapped(t.item("setup.zip")) }
  Timer { id: wait; interval: 350; onTriggered: main.go("trash:") }
  FloatingWindow { implicitWidth: 405; implicitHeight: 819; Main { id: main; anchors.fill: parent } }
  Timer { interval: 500; running: true; repeat: false; id: go; onTriggered: { try { t.steps[t.n][1]() } catch (e) { console.log("ERROR at", t.steps[t.n][0], e.message); Qt.exit(1); return } look.start() } }
  property int tries: 0
  Timer { id: look; interval: 40; onTriggered: { // wait until it has happened, for 4 seconds at most
    const s = t.steps[t.n]; try { s[2]() } catch (e) { if (++t.tries < 100) { look.start(); return } console.log("ERROR at", s[0], e.message) }
    t.tries = 0; calm.start()
  } }
  Timer { id: calm; interval: 230; onTriggered: { const s = t.steps[t.n]; main.grabToImage(r => { r.saveToFile("/tmp/shots/" + String(t.n).padStart(2, "0") + "-" + s[0] + ".png"); t.n++; if (t.n === t.steps.length) { console.log("SHOTS DONE"); Qt.exit(0) } else { go.interval = 10; go.start() } }, Qt.size(810, 1638)) } }
}
