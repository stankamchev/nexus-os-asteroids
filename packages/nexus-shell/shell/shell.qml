//@ pragma UseQApplication
// GLES for the shell only: screen capture and depth on Adreno 810.
//@ pragma Env QSG_RHI_BACKEND = opengl
//@ pragma Env FD_MESA_DEBUG = gmem
// Small texture areas: every window gets one, and there is little to put in.
// QSG_TRANSIENT_IMAGES=1 would save more, but crashes Qt 6.12.1 with the glass panels (Backdrop.qml).
//@ pragma Env QSG_ATLAS_WIDTH = 512
//@ pragma Env QSG_ATLAS_HEIGHT = 512
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Widgets
import Quickshell.Services.Notifications

ShellRoot {
  id: root
  readonly property var apps: [...DesktopEntries.applications.values].filter(e => !e.noDisplay).sort((a, b) => a.name.localeCompare(b.name))
  readonly property bool atHome: !Hyprland.focusedWorkspace || Hyprland.focusedWorkspace.id === 1
  function closeAll() { detail.close(); shade.open = launcher.open = recents.open = power.open = agent.open = false }
  // With no agent ready, asking for one leads to its setup. Simple orders need none.
  function openAgent() { closeAll(); if (Sys.agentKnown && Sys.agent === "" && !Sys.canDo) detail.page = "agent"; else agent.open = true }
  Connections { target: Sys; function onNeedAgent() { root.closeAll(); detail.page = "agent" } }
  function screenOff() { closeAll(); lock.lock(); Sys.dpms(false); sleepDelay.restart() }
  function wake() { sleepDelay.stop(); if (sleeper.running) sleeper.running = false; Sys.dpms(true) }
  // Back: the open sheet first, then the app, then home.
  function back() {
    if (Sys.locked || Alarms.up) return
    if (detail.open) detail.back()
    else if (shade.open || launcher.open || recents.open || power.open || agent.open) closeAll()
    else if (Calls.shown && !Calls.hidden) Calls.hidden = true
    else if (!atHome) { const t = ToplevelManager.activeToplevel; goBack.command = ["nexus-back", t ? t.appId : ""]; goBack.running = true }
  }
  function step(dir) { if (!Sys.locked) { closeAll(); Sys.stepWorkspace(dir) } }
  function closeApp() { const t = ToplevelManager.activeToplevel; if (!atHome && t) { Sys.say("CLOSED"); t.close() } }
  Process { id: goBack; stdout: StdioCollector { onStreamFinished: if (text.trim() === "home") Sys.home() } }
  // An app that ends leaves an empty screen: return home.
  Connections { target: ToplevelManager.toplevels; function onObjectRemovedPost() { emptied.restart() } }
  Timer { id: emptied; interval: 350; onTriggered: { const w = Hyprland.focusedWorkspace; if (!root.atHome && w && w.toplevels.values.length === 0) Sys.home() } }
  Process { id: rotator; running: Sys.sw.rotate === "on" && Sys.screenOn && !Sys.locked && !lock.waiting && !root.atHome && !Sys.demo; command: ["nexus-rotate"] }
  function pick(ids) { for (const i of ids) { const e = apps.find(a => a.id.toLowerCase() === i); if (e) return e } return null }

  SystemClock { id: clock; precision: SystemClock.Minutes; enabled: Sys.screenOn }
  readonly property var notes: server.trackedNotifications.values
  Lock {
    id: lock
    turned: rotator.running
    unread: root.notes.length; pop: root.pop; popMore: root.popMore
    onUnlocked: next => { if (next === "agent") root.openAgent(); else if (next === "camera") { const e = root.pick(["omacam"]); if (e) Sys.launch(e) } }
  }
  Agent { id: agent; notes: root.notes }

  IpcHandler {
    target: "nexus"
    function powerKey(): void { if (Calls.ringing && Sys.screenOn) Calls.send("silence"); Sys.screenOn ? root.screenOff() : root.wake() }
    function powerHeld(): void { if (!Sys.screenOn) root.wake(); else if (!Sys.locked) { root.closeAll(); power.open = true } }
    function lock(): void { root.closeAll(); lock.lock() }
    function wake(): void { root.wake() }
    function home(): void { if (!Sys.locked) { root.closeAll(); Sys.home() } }
    function agent(): void { const o = agent.open; root.closeAll(); if (!o && !Sys.locked) root.openAgent() }
    // The Essential Key: the same as the microphone on the home screen, and once more to stop.
    // Nothing new starts behind an alarm or a call, which cover the screen.
    function voice(): void {
      if (Sys.locked || !Sys.listening && (Alarms.up || Calls.shown && !Calls.hidden)) return
      if (!agent.open) root.openAgent()
      if (Sys.agent !== "" || Sys.canDo) { agent.focusInput(); Sys.toggleVoice() }
    }
    function launcher(): void { const o = launcher.open; root.closeAll(); launcher.open = !o && !Sys.locked }
    function recents(): void { const o = recents.open; root.closeAll(); recents.open = !o && !Sys.locked }
    function shade(): void { const o = shade.open; root.closeAll(); shade.open = !o && !Sys.locked }
    function back(): void { root.back() }
    function close(): void { root.closeAll() }
    function closeApp(): void { if (!Sys.locked) root.closeApp() }
    function details(page: string): void { if (!Sys.locked) { root.closeAll(); detail.page = page } }
    function volume(): void { Sys.showVolume() }
    function toast(text: string): void { Sys.say(text) }
    function status(): string { return JSON.stringify({ screen: Sys.screenOn, locked: Sys.locked, secure: lock.secure, apps: root.apps.length, battery: Sys.battery, home: root.atHome, call: Calls.shown ? Calls.shown.state : "", notifications: server.trackedNotifications.values.length, popup: root.pop ? root.pop.summary : "" }) }
  }

  // Screen off after the chosen time without touch, asleep 30 s later.
  IdleMonitor { timeout: Sys.timeout; enabled: Sys.screenOn && !Sys.stayAwake && !Alarms.lit && !Sys.demo; respectInhibitors: true; onIsIdleChanged: if (isIdle) root.screenOff() }
  Timer { id: sleepDelay; interval: 30000; onTriggered: if (Alarms.lit) restart(); else if (!Sys.screenOn && lock.secure && !Sys.demo) sleeper.running = true }
  Process {
    id: sleeper
    command: ["nexus-sleep"]
    stdout: StdioCollector {
      onStreamFinished: { if (text.trim() === "power") root.wake(); else if (!Sys.screenOn) sleepDelay.restart() }
    }
  }
  // Lock at login, like any phone. A restarted shell also locks again.
  // No reload when the files change: that would drop the lock object while locked.
  Component.onCompleted: { Quickshell.watchFiles = false; if (Quickshell.env("NEXUS_NO_LOCK") !== "1") lock.lock() }

  NotificationServer {
    id: server
    bodySupported: true; actionsSupported: true; imageSupported: true; keepOnReload: true
    onNotification: n => { n.tracked = true; if (!n.lastGeneration) root.announce(n) }
  }
  // When each one came. An app may change a notification later (the next message of a chat): that counts as new.
  property var arrived: ({})
  function stamp(n) { const a = {}; for (const o of notes) if (arrived[o.id]) a[o.id] = arrived[o.id]; a[n.id] = Date.now(); arrived = a }
  Instantiator {
    model: server.trackedNotifications
    delegate: Connections {
      required property var modelData
      target: modelData
      Component.onCompleted: if (!root.arrived[modelData.id]) root.stamp(modelData)
      function onSummaryChanged() { root.stamp(modelData) }
      function onBodyChanged() { root.stamp(modelData) }
    }
  }
  // Like on any phone: a card over whatever is open, a buzz and a sound.
  property var pop: null
  property int popMore: 0
  function announce(n) {
    if (Sys.sw.dnd === "on" || n.urgency === NotificationUrgency.Low) return
    const loud = n.urgency === NotificationUrgency.Critical
    popMore = pop ? popMore + 1 : 0
    pop = n
    popTimer.interval = loud ? 30000 : 6000
    popTimer.restart()
    if (!Calls.ringing) Sys.buzz(loud, n.hints["suppress-sound"] === true)
    if (loud && !Sys.screenOn && !Calls.near) wake() // it goes dark again after the usual time
  }
  function unpop() { const n = pop; pop = null; popMore = 0; popTimer.stop(); if (n && n.transient) n.expire() }
  // What a tap means: the sender's own action, else the app itself.
  function openNote(n) {
    const a = [...n.actions].find(x => x.identifier === "default")
    unpop()
    if (a) { closeAll(); a.invoke(); return }
    const w = n.desktopEntry ? ToplevelManager.toplevels.values.find(t => t.appId.toLowerCase() === n.desktopEntry.toLowerCase()) : null
    if (w) { closeAll(); w.activate(); n.dismiss() } else shade.open = true
  }
  Timer { id: popTimer; onTriggered: root.unpop() }
  Connections { target: root.pop; function onClosed() { root.pop = null; root.popMore = 0 } }
  PanelWindow {
    visible: root.pop !== null && !Sys.locked && !shade.open && !(Calls.shown && !Calls.hidden) && !Alarms.up
    color: "transparent"
    anchors.top: true
    margins.top: 50
    implicitWidth: 389; implicitHeight: 230
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "nexus-popup"
    WlrLayershell.layer: WlrLayer.Overlay
    mask: Region { item: card }
    PopCard {
      id: card
      width: parent.width; n: root.pop; more: root.popMore
      onTapped: root.openNote(n)
      onHidden: root.unpop()
      onGone: { const x = n; root.unpop(); x.dismiss() }
      onChosen: a => { root.unpop(); root.closeAll(); a.invoke() }
    }
  }

  PanelWindow {
    visible: Sys.volumeShown && !Sys.locked
    color: "transparent"
    anchors.top: true
    margins.top: 56
    implicitWidth: 320; implicitHeight: 76
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "nexus-volume"
    WlrLayershell.layer: WlrLayer.Overlay
    VolumeBar {}
  }

  // Calls light the screen; at the ear the panel goes dark without locking.
  Connections {
    target: Calls
    function onRang() { root.closeAll(); if (!Sys.screenOn) root.wake() }
    function onNearChanged() { if (!Calls.speaker && Sys.screenOn) Sys.panel(!Calls.near) }
  }
  LazyLoader {
    active: Calls.shown !== null && !Calls.hidden && !Sys.locked
    PanelWindow {
      color: Theme.base
      anchors { top: true; bottom: true; left: true; right: true }
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "nexus-call"
      WlrLayershell.layer: WlrLayer.Overlay
      CallView { anchors.fill: parent }
    }
  }

  Connections { target: Alarms; function onRang() { root.closeAll(); if (!Sys.screenOn) root.wake() } }
  LazyLoader {
    active: Alarms.up && !Sys.locked
    PanelWindow {
      color: Theme.base
      anchors { top: true; bottom: true; left: true; right: true }
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "nexus-alarm"
      WlrLayershell.layer: WlrLayer.Overlay
      AlarmView { anchors.fill: parent }
    }
  }

  // Wallpaper and home screen in one window: one full picture less to keep and to put together.
  PanelWindow {
    color: Theme.base
    anchors { top: true; bottom: true; left: true; right: true }
    WlrLayershell.namespace: "nexus-home"
    WlrLayershell.layer: WlrLayer.Background
    exclusionMode: ExclusionMode.Ignore
    Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; source: Theme.wallpaper }
    Home {
      anchors { fill: parent; topMargin: bar.exclusiveZone; bottomMargin: navBar.exclusiveZone }
      visible: root.atHome // not behind see-through terminals
      notes: root.notes
      dock: [
        { name: "Phone", code: 0xF03F2, app: root.pick(["org.omamobile.phone", "org.gnome.calls"]) },
        { name: "Browser", code: 0xF059F, app: root.pick(["nexus-browser", "brave-browser", "chromium", "firefox"]) },
        { name: "Camera", code: 0xF0D5D, app: root.pick(["omacam"]) },
        { name: "Files", code: 0xF0256, app: root.pick(["nexus-files", "org.gnome.nautilus"]) }
      ]
      onOpenAgent: root.openAgent()
      onOpenApps: { root.closeAll(); launcher.open = true }
    }
  }

  // Taller on the home screen, one row over apps. The camera hole is in the middle.
  PanelWindow {
    id: bar
    readonly property bool tall: root.atHome && !agent.open && !detail.open
    implicitHeight: tall ? 66 : 44; color: "transparent"
    anchors { top: true; left: true; right: true }
    exclusiveZone: 44
    WlrLayershell.namespace: "nexus-bar"
    WlrLayershell.layer: WlrLayer.Top
    component Chip: Rectangle {
      property alias text: chipText.text
      property color tint: Theme.amber
      width: chipText.implicitWidth + 9; height: 17; radius: 3; color: "transparent"; border { width: 1; color: Theme.dim }
      Label { id: chipText; anchors.centerIn: parent; font.pixelSize: 10; color: parent.tint }
    }
    Rectangle { anchors.fill: parent; visible: !root.atHome || detail.open; color: Theme.base }
    Frame {
      anchors { fill: parent; leftMargin: bar.tall ? 11 : 4; rightMargin: bar.tall ? 11 : 4; topMargin: bar.tall ? 9 : 4; bottomMargin: bar.tall ? 3 : 2 }
      arm: 14; cut: 7; backTop: root.atHome && !detail.open ? 0 : -1
      Icon { id: logo; x: 11; anchors.verticalCenter: parent.verticalCenter; code: 0xF303; font.pixelSize: bar.tall ? 30 : 20 }
      Label { visible: agent.open || Sys.toast !== "" || Calls.hidden; x: 42; y: bar.tall ? 8 : 11; width: 124; font.pixelSize: 11; color: Theme.amber; text: Calls.hidden && Calls.shown ? "CALL " + Calls.time(Calls.current) : Sys.toast || agent.header }
      Row {
        visible: !agent.open && Sys.toast === "" && !Calls.hidden; x: bar.tall ? 52 : 42; y: bar.tall ? 7 : 11; spacing: 4
        Repeater {
          model: Hyprland.workspaces.values.filter(w => w.id > 0).sort((a, b) => a.id - b.id).slice(0, 3)
          Chip { required property var modelData; required property int index; readonly property bool here: Hyprland.focusedWorkspace === modelData; text: (here ? "NAV-0" : "0") + (index + 1); border.color: here ? Theme.amber : Theme.dim }
        }
      }
      Row {
        anchors { right: parent.right; rightMargin: 10 } y: bar.tall ? 7 : 11; spacing: 4
        Chip { visible: Sys.tech !== "" || Sys.wifiName !== ""; text: Sys.wifi && Sys.wifiName ? "WIFI" : Sys.tech }
        Chip { text: Sys.battery + "%" + (Sys.charging ? "+" : "") }
        Chip { visible: bar.tall; text: Sys.failed ? "SYS//" + Sys.failed : "SYS//OK"; tint: Sys.failed ? Theme.warn : Theme.amber }
        Label { text: Qt.formatTime(clock.date, "HH:mm"); font.pixelSize: 13; color: Theme.amber }
      }
      Rectangle { visible: bar.tall; x: 50; y: 28; width: parent.width - 50; height: 1; color: "#66907040" }
      Label { visible: bar.tall; x: 50; y: 33; width: parent.width - 54; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 11; color: Theme.amber; text: "TYRELL CORP // SYS-MONITOR // VOIGHT-KAMPFF" }
    }
    // Pull down for quick settings; a tap opens them too. The logo opens all apps.
    MouseArea {
      anchors.fill: parent
      property real y0
      property bool pulling: false
      onPressed: m => { y0 = m.y; pulling = false }
      onPositionChanged: m => {
        if (!pulling && m.y - y0 > 8) { pulling = true; root.closeAll(); Sys.refresh() }
        if (pulling) shade.dragTo((m.y - y0) / 480)
      }
      onReleased: m => {
        if (pulling) shade.settle(shade.pull > 0.2)
        else { root.closeAll(); if (m.x < 56) launcher.open = true; else if (Calls.hidden) Calls.hidden = false; else shade.open = true }
      }
      onCanceled: if (pulling) shade.settle(false)
    }
  }

  // Previous screen (hold: close the app), home (on the home screen: all apps; hold: recent apps), next screen
  PanelWindow {
    id: navBar
    implicitHeight: 34; color: root.atHome && !detail.open ? "transparent" : Theme.base
    anchors { bottom: true; left: true; right: true }
    exclusiveZone: 34
    WlrLayershell.namespace: "nexus-handle"
    WlrLayershell.layer: WlrLayer.Top
    Row {
      anchors.fill: parent
      component Nav: Item {
        id: nav
        property int code
        signal tapped()
        signal held()
        width: parent.width / 3; height: parent.height
        Rectangle { anchors { fill: parent; margins: 3 } radius: 6; color: Theme.dim; visible: navArea.pressed }
        Icon { visible: nav.code > 0; anchors.centerIn: parent; code: nav.code; color: Theme.text }
        MouseArea { id: navArea; anchors.fill: parent; property bool was; onPressed: was = false; onPressAndHold: { was = true; nav.held() } onClicked: if (!was) nav.tapped() }
      }
      Nav { code: 0xF0141; onTapped: root.step(-1); onHeld: root.closeApp() }
      Nav {
        onTapped: { const apps = root.atHome && !agent.open && !launcher.open && !detail.open; root.closeAll(); if (apps) launcher.open = true; else Sys.home() }
        onHeld: { root.closeAll(); recents.open = true }
        Rectangle { anchors.centerIn: parent; width: 96; height: 4; radius: 2; color: Theme.text }
      }
      Nav { code: 0xF0142; onTapped: root.step(1) }
    }
  }

  // Back by swiping in from either edge
  component Edge: PanelWindow {
    id: edge
    property bool rightSide: false
    property real far: 0
    visible: !Sys.locked && Sys.screenOn && (!root.atHome || agent.open || detail.open)
    implicitWidth: 64; color: "transparent"
    anchors { top: true; bottom: true; left: !rightSide; right: rightSide }
    margins { top: 60; bottom: 40 }
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "nexus-edge"
    WlrLayershell.layer: WlrLayer.Overlay
    mask: Region { item: strip }
    Item { id: strip; width: 13; height: parent.height; x: edge.rightSide ? parent.width - width : 0
      MouseArea {
        anchors.fill: parent; preventStealing: true
        property real x0
        onPressed: m => { x0 = m.x; knob.at = m.y }
        onPositionChanged: m => edge.far = Math.max(0, Math.min(1, (edge.rightSide ? x0 - m.x : m.x - x0) / 60))
        onReleased: { if (edge.far >= 1) root.back(); edge.far = 0 }
        onCanceled: edge.far = 0
      }
    }
    Rectangle {
      id: knob
      property real at
      visible: edge.far > 0.1; opacity: edge.far
      width: 40; height: 40; radius: 20; color: edge.far >= 1 ? Theme.amber : Theme.base; border { width: 1; color: Theme.amber }
      y: Math.max(0, Math.min(parent.height - 40, at - 20)); x: edge.rightSide ? 64 - edge.far * 52 : edge.far * 52 - 40
      Icon { anchors.centerIn: parent; code: 0xF0141; color: edge.far >= 1 ? Theme.base : Theme.amber }
    }
  }
  Edge {}
  Edge { rightSide: true }

  Layer {
    id: launcher; name: "launcher"
    GridView {
      anchors { fill: parent; topMargin: 56; margins: 12; bottomMargin: 30 }
      cellWidth: width / 4; cellHeight: 98; clip: true
      model: root.apps
      delegate: AppIcon { required property var modelData; app: modelData; width: GridView.view.cellWidth; onChosen: { launcher.open = false; Sys.launch(app) } }
    }
  }

  Layer {
    id: recents; name: "recents"
    ListView {
      id: running
      anchors { fill: parent; topMargin: 56; leftMargin: 14; rightMargin: 14; bottomMargin: 100 }
      spacing: 10; clip: true
      model: ToplevelManager.toplevels
      header: Label { height: 28; text: "OPEN APPS // SWIPE AWAY TO CLOSE"; color: Theme.amber; visible: running.count > 0 }
      delegate: Swipe {
        id: card
        required property var modelData
        width: ListView.view.width; height: 72
        onGone: modelData.close()
        Button { width: parent.width - 72; height: 72; text: card.modelData.title || card.modelData.appId; sub: card.modelData.appId; onClicked: { recents.open = false; card.modelData.activate() } }
        Button { x: parent.width - 64; width: 64; height: 72; size: 20; text: "\u2715"; onClicked: card.modelData.close() }
      }
      Label { anchors.centerIn: parent; visible: parent.count === 0; text: "NO OPEN APPS"; color: Theme.dim }
    }
    Button {
      visible: running.count > 0
      anchors { bottom: parent.bottom; bottomMargin: 44; horizontalCenter: parent.horizontalCenter } width: 180; height: 46; text: "CLOSE ALL"
      onClicked: { [...ToplevelManager.toplevels.values].forEach(t => t.close()); recents.open = false }
    }
  }

  Detail { id: detail }
  Shade {
    id: shade
    time: clock.date; notes: root.notes; arrived: root.arrived
    onDetail: page => { root.closeAll(); detail.page = page }
    onAgent: root.openAgent()
    onPower: { root.closeAll(); power.open = true }
    onLock: { root.closeAll(); lock.lock() }
  }

  Layer {
    id: power; name: "power"
    Column {
      anchors.centerIn: parent
      spacing: 12
      Button { width: 240; height: 60; text: "LOCK"; onClicked: { power.open = false; lock.lock() } }
      Button { width: 240; height: 60; text: "RESTART"; sub: "HOLD"; onHeld: Sys.run(["systemctl", "reboot"]) }
      Button { width: 240; height: 60; text: "POWER OFF"; sub: "HOLD"; onHeld: Sys.run(["systemctl", "poweroff"]) }
      Button { width: 240; height: 60; text: "CANCEL"; onClicked: power.open = false }
    }
  }
}
