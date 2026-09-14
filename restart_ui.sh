#!/usr/bin/env bash
set -euo pipefail
cd /data/openpilot

mapfile -t pids < <(ps -eo pid,args | awk '/selfdrive[.]ui[.]ui/ && !/awk/ {print $1}')
if ((${#pids[@]})); then
  kill "${pids[@]}" || true
fi

for _ in 1 2 3 4 5; do
  sleep 1
  if ps -eo args | awk '/selfdrive[.]ui[.]ui/ && !/awk/ {found=1} END {exit !found}'; then
    echo ui restarted
    exit 0
  fi
done

export PYTHONPATH=/data/openpilot
nohup /data/openpilot/.venv/bin/python -m openpilot.selfdrive.ui.ui >/tmp/ui_restart.log 2>&1 &
echo ui started pid $!
