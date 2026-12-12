#!/bin/sh
# Bird's engine, at every boot of an Atelier machine (called by /opt/bird-atelier/start.sh, as root): the installed
# tree is checked against its manifest (sha256 of every file); the seal /opt/bird-engine/.verified is written when it
# matches, removed when it does not. Without the seal the launcher refuses to start the engine and Bird's own loop
# runs the turn (docs/ENGINE.md « Image »). A machine without the engine: nothing to do.
[ -f /opt/bird-engine/manifest.json ] || exit 0
exec /usr/bin/python3 -I /opt/bird-engine/engine_manifest.py verify
