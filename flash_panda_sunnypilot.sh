#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/data/sunnypilot"
FIRMWARE="$PROJECT_DIR/panda/board/obj/panda.bin.signed"
MANAGER_PATTERN='^python3 ./manager.py$'

cd "$PROJECT_DIR"
source .venv/bin/activate
export PYTHONPATH="$PROJECT_DIR"

echo "Building Panda firmware..."
scons -j"$(nproc)" panda/board

echo "Build output:"
cat "$PROJECT_DIR/panda/board/obj/version"
ls -lh "$FIRMWARE"

MANAGER_PID="$(pgrep -o -f "$MANAGER_PATTERN" || true)"
if [[ -n "$MANAGER_PID" ]]; then
  echo "Stopping manager PID: $MANAGER_PID"
  kill -TERM "$MANAGER_PID"

  echo "Waiting for manager to stop..."
  while pgrep -f "$MANAGER_PATTERN" >/dev/null; do
    sleep 1
  done
  echo "Manager has stopped."
else
  echo "Manager is already stopped."
fi

python3 - <<'PY'
from panda import Panda

firmware = "/data/sunnypilot/panda/board/obj/panda.bin.signed"

with Panda(cli=False) as p:
  print("Panda serial:", p.get_usb_serial())
  print("Before:", p.get_version())
  print("Hardware type:", p.get_type().hex())
  print("Flashing:", firmware)
  p.flash(fn=firmware)
  print("Flash complete")
PY

python3 - <<'PY'
from panda import Panda

with Panda(cli=False) as p:
  print("Firmware:", p.get_version())
  print("Hardware type:", p.get_type().hex())
  print("Bootstub:", p.bootstub)
  health = p.health()
  print("uptime:", health["uptime"])
  print("faults:", health["faults"])
PY
