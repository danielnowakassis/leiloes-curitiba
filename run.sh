#!/usr/bin/env bash
# Update all sources, then serve the map on http://localhost:8765 and open it.
# (Serving over http instead of file:// keeps map tile servers happy.)
cd "$(dirname "$0")"
.venv/bin/python update.py "$@" || exit 1
PORT=8765
if ! curl -s -o /dev/null "http://localhost:$PORT/map.html"; then
  nohup .venv/bin/python -m http.server $PORT --bind 127.0.0.1 >/dev/null 2>&1 &
  sleep 1
fi
xdg-open "http://localhost:$PORT/map.html" >/dev/null 2>&1 &
echo "Map: http://localhost:$PORT/map.html"
