#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/../.venv/bin/python"
[ -x "$PY" ] || { echo "Run SETUP_MAC.command in the repo root first!"; read -p "Press Enter..."; exit 1; }
"$PY" -I -B "$DIR/../transport/camera_tests/CT6_memory_read_check/fx6_run.py" check --go --firmware-shown 6.02
read -p "Done. Press Enter to close..."
