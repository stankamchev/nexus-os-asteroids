pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Services.UPower
import Quickshell.Services.Pipewire
import Quickshell.Bluetooth

// Phone state and the commands that change it
Singleton {
  id: root
  property bool screenOn: true
  property bool locked: false
  // Every switch as nexus-state reports it, and the ones still changing
  property var sw: ({})
  property var waiting: ({})
  readonly property bool wifi: sw.wifi === "on"
  readonly property bool data: sw.data === "on"
  readonly property bool stayAwake: sw.awake === "on"
  readonly property int timeout: parseInt(sw.timeout) || 60
  // Programs that may be installed
  function can(what) { return (" " + (sw.can || "") + " ").includes(" " + what + " ") }
  readonly property bool canDo: can("do")
  readonly property bool canAlarm: can("alarm")
  readonly property bool canCharge: can("charge")
  property string wifiName: ""
  property string carrier: ""
  property string tech: ""
  property real brightness: 0.5
  property string toast: ""
  property var info: ({})
  property int temp: 0
  property int failed: 0
  property int updates: 0
  property string agent: ""      // the active one, if it can start
  property bool agentKnown: false
  signal needAgent()
  property bool listening: false
  property string voice: ""
  readonly property bool voiceBusy: listening || /transcri|process|output|typing/i.test(voice) // words may still come
  readonly property var bat: UPower.displayDevice
  readonly property int battery: bat && bat.ready ? Math.round(bat.percentage * 100) : 0
  readonly property bool charging: bat && bat.ready && (bat.state === UPowerDeviceState.Charging || bat.state === UPowerDeviceState.FullyCharged)
  readonly property var sink: Pipewire.defaultAudioSink
  readonly property real volume: sink && sink.audio ? sink.audio.volume : 0
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/nexus"
  readonly property bool demo: Quickshell.env("NEXUS_TEST") === "1"

  readonly property var source: Pipewire.defaultAudioSource
  PwObjectTracker { objects: [root.sink, root.source] }
  // Switches the shell can see for itself; nexus-state tells the rest.
  function own() {
    const on = x => x ? "on" : "off"
    return { sound: on(!sink || !sink.audio || !sink.audio.muted), mic: on(!source || !source.audio || !source.audio.muted),
             bluetooth: on(Bluetooth.defaultAdapter && Bluetooth.defaultAdapter.enabled), saver: on(PowerProfiles.profile === PowerProfile.PowerSaver) }
  }
  // A change shows at once, unless a switch is still waiting for what was asked of it.
  readonly property var live: own()
  onLiveChanged: { const now = Object.assign({}, live); for (const k in now) if (waiting[k]) now[k] = waiting[k].want; sw = Object.assign({}, sw, now) }
  function setVolume(v) { if (sink && sink.audio) sink.audio.volume = v }
  property int _wantBright: -1
  property int _sentBright: -1
  Timer {
    id: brightTimer; interval: 40
    onTriggered: {
      if (root._wantBright >= 0 && root._wantBright !== root._sentBright && !root.demo) {
        root._sentBright = root._wantBright
        Quickshell.execDetached(["brightnessctl", "-q", "-c", "backlight", "set", root._sentBright + "%"])
      }
    }
  }
  function setBrightness(v) {
    brightness = v
    const pct = Math.max(1, Math.round(v * 100))
    if (pct !== _wantBright) { _wantBright = pct; if (!brightTimer.running) brightTimer.start() }
  }
  function run(cmd) { if (!demo) Quickshell.execDetached(cmd); refreshSoon.restart() }
  function flip(name) {
    const want = sw[name] === "on" ? "off" : "on"
    sw = Object.assign({}, sw, { [name]: want })
    waiting = Object.assign({}, waiting, { [name]: { want: want, until: Date.now() + (["data", "hotspot", "airplane", "location"].includes(name) ? 30000 : 6000) } })
    run(["sh", "-c", 'nexus-toggle "$1" "$2" >/dev/null 2>&1 || nexus-ipc toast "$1 // FAILED"', "sh", name, want])
  }
  function nextTimeout() {
    const steps = [30, 60, 120, 300, 600], next = steps[(steps.indexOf(timeout) + 1) % steps.length]
    sw = Object.assign({}, sw, { timeout: String(next) })
    run(["nexus-toggle", "timeout", String(next)])
  }
  function screenshot() {
    run(["sh", "-c", 'sleep 0.6; d=$HOME/Pictures/Screenshots; mkdir -p "$d"; f=$d/$(date +%F_%H-%M-%S).png; grim "$f" && nexus-ipc toast "SCREENSHOT SAVED"'])
  }
  property bool volumeShown: false
  function showVolume() { volumeShown = true; volumeTimer.restart() }
  Timer { id: volumeTimer; interval: 1800; onTriggered: root.volumeShown = false }
  function say(t) { toast = t; toastTimer.restart() }
  // One short buzz, or two long ones with a warning sound. Muting the phone mutes the sound.
  property double buzzed: 0
  function buzz(loud, silent) {
    if (Date.now() - buzzed < 2500 && !loud) return
    buzzed = Date.now()
    if (loud) run(["fbcli", "-E", "message-new-sms", "-S", "/usr/share/sounds/freedesktop/stereo/dialog-warning.oga"])
    else run(["fbcli", "-E", "message-new-instant"].concat(silent ? ["-P", "quiet"] : []))
  }
  function ask(text) { if (agentKnown && agent === "") needAgent(); else run(["nexus-agent", text]) }
  function toggleVoice() { run(["voxtype", "record", "toggle"]); voiceSoon.restart() }
  function home() { Hyprland.dispatch("hl.dsp.focus({ workspace = '1' })") }
  // One open screen to the left (-1) or right (1), and around at the ends. Hyprland
  // forgets an empty workspace 1, but home always counts.
  function stepWorkspace(dir) {
    const ids = [...new Set([1, ...Hyprland.workspaces.values.map(w => w.id).filter(i => i > 0)])].sort((a, b) => a - b)
    const now = Hyprland.focusedWorkspace, at = Math.max(0, ids.indexOf(now ? now.id : 1))
    const target = ids[(at + dir + ids.length) % ids.length]
    if (ids.length > 1) Hyprland.dispatch("hl.dsp.focus({ workspace = '" + target + "' })")
  }
  function launch(entry) {
    // Every app gets a workspace of its own; workspace 1 stays the home screen.
    Hyprland.dispatch("hl.dsp.focus({ workspace = 'emptynm' })")
    entry.execute()
  }
  function dpms(on) {
    screenOn = on
    panel(on)
    if (on) refresh()
  }
  // Hyprland gives up when an app keeps drawing as the panel goes off, and then
  // believes it is off. Look at the panel itself, and ask again if it is lit.
  property bool panelOn: true
  property int panelTries: 0
  function panel(on) { panelOn = on; panelTries = 0; panelAgain.stop(); sendPanel(on); if (on) panelLook.stop(); else panelLook.restart() }
  function sendPanel(on) { Hyprland.dispatch("hl.dsp.dpms({ action = '" + (on ? "enable" : "disable") + "' })") }
  Timer { id: panelLook; interval: 1500; onTriggered: if (!root.panelOn) panelState.running = true }
  Timer { id: panelAgain; interval: 150; onTriggered: if (!root.panelOn) { root.sendPanel(false); panelLook.restart() } }
  Process {
    id: panelState
    command: ["sh", "-c", 'cat ${NEXUS_PANEL:-/sys/class/drm/card*-DSI-*/dpms}']
    stdout: StdioCollector {
      onStreamFinished: if (text.trim() === "On" && !root.panelOn && root.panelTries < 4) { root.panelTries++; root.sendPanel(true); panelAgain.restart() }
    }
  }
  function refresh() { voiceFile.reload(); if (probe.running) refreshSoon.restart(); else probe.running = true }
  function networkChanged() { if (screenOn) refreshSoon.restart() }

  Timer { id: toastTimer; interval: 1800; onTriggered: root.toast = "" }
  Timer { id: refreshSoon; interval: 900; onTriggered: root.refresh() }
  // Once a minute; a change of the network, a switch or waking up asks at once.
  Timer { interval: 60000; running: root.screenOn; repeat: true; triggeredOnStart: true; onTriggered: root.refresh() }
  Process {
    id: probe
    command: ["nexus-state"]
    property var seen: ({})
    onStarted: seen = {}
    onExited: {
      // A switch that was just tapped keeps its new state until it is reached.
      const w = {}, got = Object.assign({}, seen, root.own())
      for (const k in root.waiting) if (got[k] !== root.waiting[k].want && Date.now() < root.waiting[k].until) { w[k] = root.waiting[k]; got[k] = w[k].want }
      root.waiting = w; root.sw = got
      if (Object.keys(w).length) refreshSoon.restart()
    }
    stdout: SplitParser {
      onRead: line => {
        const i = line.indexOf("="), k = line.slice(0, i), v = line.slice(i + 1)
        probe.seen[k] = v
        if (k === "wifiName") root.wifiName = v
        else if (k === "carrier") root.carrier = v === "--" ? "" : v
        else if (k === "tech") root.tech = v.includes("5gnr") ? "5G" : v.includes("lte") ? "LTE" : v === "--" ? "" : v.toUpperCase()
        else if (k === "temp") root.temp = Math.round((parseInt(v) || 0) / 1000)
        else if (k === "failed") root.failed = parseInt(v) || 0
        else if (k === "mem" || k === "up") root.info = Object.assign({}, root.info, { [k]: v })
        else if (k === "light" && v !== "") root.brightness = parseInt(v) / 100
      }
    }
  }

  // Things that rarely change
  property double _slowAt: 0
  property int slowEvery: 3600000
  function runSlow() {
    const now = Date.now()
    if (slow.running) return
    if (_slowAt > 0 && now >= _slowAt && now - _slowAt < slowEvery) {
      slowTimer.interval = Math.max(1000, slowEvery - (now - _slowAt))
      return
    }
    _slowAt = now
    slowTimer.interval = slowEvery
    slow.running = true
  }
  Timer { id: slowTimer; interval: root.slowEvery; running: root.screenOn; repeat: true; triggeredOnStart: true; onTriggered: root.runSlow() }
  // The voice program keeps its state in a file.
  FileView {
    id: voiceFile
    path: (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/voxtype/state"
    watchChanges: true; printErrors: false
    onFileChanged: reload()
    onLoaded: { root.voice = text().trim(); root.listening = /record|listen/i.test(root.voice) }
    onLoadFailed: { root.voice = ""; root.listening = false }
  }
  Timer { interval: 1000; running: root.screenOn && (root.voiceBusy || voiceSoon.running); repeat: true; onTriggered: voiceFile.reload() }
  Timer { id: voiceSoon; interval: 5000 }
  Process {
    id: slow
    command: ["sh", "-c", `
      echo "user=$(id -un)"
      echo "host=$(tr -d '\\0' < /proc/device-tree/model 2>/dev/null || uname -n)"
      echo "kernel=$(uname -r | cut -d- -f1,2)"
      echo "arch=$(uname -m)"
      echo "pkgs=$(pacman -Qq 2>/dev/null | wc -l)"
      echo "updates=$(pacman -Qu 2>/dev/null | grep -vc '\\[ignored\\]')"
      echo "agent=$(nexus-agent --which 2>/dev/null)"
    `]
    stdout: SplitParser {
      onRead: line => {
        const i = line.indexOf("="), k = line.slice(0, i), v = line.slice(i + 1)
        if (k === "updates") root.updates = parseInt(v) || 0
        else if (k === "agent") { root.agent = v; root.agentKnown = true }
        else root.info = Object.assign({}, root.info, { [k]: v })
      }
    }
  }
}
