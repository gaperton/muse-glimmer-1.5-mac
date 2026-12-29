#!/usr/bin/env bash
# Show whether Splash and the profile proxy are running.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi
STATE_DIR="${MUSE_STATE_DIR:-$HOME/.muse-glimmer-1.5-mac}"
RUN_DIR="$STATE_DIR/run"
PORT_PUBLIC="${MUSE_PORT:-8001}"
PORT_INTERNAL="${MUSE_INTERNAL_PORT:-8002}"

echo "State dir: $STATE_DIR"
if launchctl print "gui/$(id -u)/com.gaperton.muse-glimmer" >/dev/null 2>&1; then
  echo "service: LaunchAgent loaded (com.gaperton.muse-glimmer)"
else
  echo "service: LaunchAgent not loaded"
fi
for name in splash proxy; do
  pid_file="$RUN_DIR/$name.pid"
  if [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null; then
    echo "$name: running (pid $(cat "$pid_file"))"
  else
    echo "$name: not running"
  fi
done

echo -n "Splash /ready (127.0.0.1:$PORT_INTERNAL): "
curl -fsS --max-time 3 "http://127.0.0.1:${PORT_INTERNAL}/ready" 2>/dev/null || echo "not responding"
echo
echo -n "Profile proxy /v1/models (127.0.0.1:$PORT_PUBLIC): "
curl -fsS --max-time 3 "http://127.0.0.1:${PORT_PUBLIC}/v1/models" 2>/dev/null \
  | python3 -c 'import json,sys; print([m["id"] for m in json.load(sys.stdin).get("data",[])])' 2>/dev/null || echo "not responding"
echo "Logs: $STATE_DIR/logs/splash.log, $STATE_DIR/logs/proxy.log"
