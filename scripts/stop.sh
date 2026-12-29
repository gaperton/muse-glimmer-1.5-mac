#!/usr/bin/env bash
# Stop the Splash process and proxy started by scripts/start.sh.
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
SERVICE_LABEL="com.gaperton.muse-glimmer"
SERVICE_DOMAIN="gui/$(id -u)"

# If this stack is managed by the LaunchAgent, stop the service first. The
# service supervisor calls this script with MUSE_SERVICE_STOP=1 from its own
# TERM trap, so that path only stops the child processes.
if [ "${MUSE_SERVICE_STOP:-0}" != "1" ] && launchctl print "$SERVICE_DOMAIN/$SERVICE_LABEL" >/dev/null 2>&1; then
  echo "service: booting out $SERVICE_LABEL"
  launchctl bootout "$SERVICE_DOMAIN/$SERVICE_LABEL" 2>/dev/null || true
  sleep 2
fi

stop_group() {
  local name="$1" pid_file="$2" pid i
  if [[ ! -f "$pid_file" ]]; then
    echo "$name: no pid file ($pid_file)"
    return 0
  fi
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
    echo "$name: not running (stale pid ${pid:-none})"
    rm -f "$pid_file"
    return 0
  fi
  # Each service is started with start_new_session=True, so the recorded PID is
  # also its process-group id; this takes the launcher and its children together.
  kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
  for ((i = 0; i < 40; i++)); do
    if ! kill -0 "$pid" 2>/dev/null; then
      rm -f "$pid_file"
      echo "$name: stopped"
      return 0
    fi
    sleep 0.25
  done
  kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
  rm -f "$pid_file"
  echo "$name: killed (force)"
}

stop_group "proxy" "$RUN_DIR/proxy.pid"
stop_group "splash" "$RUN_DIR/splash.pid"
