#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Validate echo-cancel.conf structure and key settings via spa-json-dump."""
import json
import pathlib
import subprocess

conf = pathlib.Path(__file__).resolve().parent.parent / "echo-cancel.conf"
raw = subprocess.check_output(["spa-json-dump", str(conf)], text=True)
cfg = json.loads(raw)

log_level = int(cfg["context.properties"]["log.level"])
assert log_level >= 2, f"expected context.properties.log.level >= 2, got {log_level}"

mods = [m for m in cfg["context.modules"] if m.get("name") == "libpipewire-module-echo-cancel"]
assert len(mods) == 1, f"expected 1 echo-cancel module, found {len(mods)}"
args = mods[0]["args"]

cap = args["capture.props"]
assert "node.force-quantum" in cap, "node.force-quantum must be inside capture.props"
force_quantum = int(cap["node.force-quantum"])
assert force_quantum >= 1024, f"capture.props node.force-quantum too small: {force_quantum}"
assert cap["target.object"] == "alsa_input.platform-sound.HiFi__Mic__source"

lat_num, lat_den = (int(x) for x in str(args["node.latency"]).split("/", 1))
assert lat_den == int(args["audio.rate"]) == 48000, f"unexpected node.latency rate: {args['node.latency']}"
assert lat_num % 480 == 0 and lat_num >= force_quantum, (
    f"node.latency {lat_num}/{lat_den} must be a multiple of 480 and >= {force_quantum}"
)

src = args["source.props"]
assert int(src["priority.session"]) == 1900, f"expected priority.session = 1900, got {src.get('priority.session')}"

aec = args["aec.args"]
assert aec["webrtc.gain_control"] is True
assert aec["webrtc.high_pass_filter"] is True
assert aec["webrtc.noise_suppression"] is True
