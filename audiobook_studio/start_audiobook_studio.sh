#!/usr/bin/env bash
# Third Moon Audiobook Studio - Linux (Vision) launcher.
# Starts the studio in the background if it isn't already running, then opens it in the browser.
cd "$(dirname "$(readlink -f "$0")")"
export PYTHONUTF8=1
PORT=8765
PY="$HOME/ChatterboxTurbo/venv/bin/python"
[ -x "$PY" ] || PY=python3

if ! curl -s -o /dev/null "http://localhost:$PORT/"; then
  mkdir -p data
  AUDIOBOOK_NO_BROWSER=1 nohup "$PY" -m app >> data/server.log 2>&1 &
  for i in $(seq 1 40); do
    curl -s -o /dev/null "http://localhost:$PORT/" && break
    sleep 0.5
  done
fi
xdg-open "http://localhost:$PORT/" >/dev/null 2>&1 &
