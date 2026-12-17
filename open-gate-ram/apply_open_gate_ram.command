#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/../.venv/bin/python"
[ -x "$PY" ] || { echo "Run SETUP_MAC.command in the repo root first!"; read -p "Press Enter..."; exit 1; }
echo "100% RAM-only FX6 6.02 Open Gate (battery pull restores stock)."
"$PY" -I -B "$DIR/../transport/camera_tests/CT6_memory_read_check/fx6_apply.py" --go --firmware-shown 6.02 "$@"
read -p "Done. Press Enter to close..."
