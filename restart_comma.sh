#!/usr/bin/env bash
# Reload Python-only changes without scons, and without the 5-finger factory reset.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREBUILT="$ROOT/prebuilt"

touch /tmp/booted
touch "$PREBUILT"

# If this script lives in the comma tmux session, systemctl restart kills us
# before we can delete prebuilt. Always schedule a cleanup first.
(
  for _ in $(seq 1 40); do
    if pgrep -f "openpilot.selfdrive.ui.ui" >/dev/null 2>&1; then
      rm -f "$PREBUILT"
      exit 0
    fi
    sleep 1
  done
  rm -f "$PREBUILT"
) >/dev/null 2>&1 &
disown || true

sudo systemctl restart comma

for _ in $(seq 1 40); do
  if pgrep -f "openpilot.selfdrive.ui.ui" >/dev/null 2>&1; then
    rm -f "$PREBUILT"
    echo "UI ready"
    exit 0
  fi
  sleep 1
done

rm -f "$PREBUILT"
echo "comma restarted; UI not seen yet" >&2
exit 1
