#!/usr/bin/env bash
# Foreground supervisor for the single LaunchAgent: keeps Splash + proxy alive.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

STATE_DIR="${MUSE_STATE_DIR:-$HOME/.muse-glimmer-1.5-mac}"
LOG_DIR="$STATE_DIR/logs"
mkdir -p "$LOG_DIR"

log() { printf '[service] %s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

healthy() {
  curl -fsS --max-time 3 "http://127.0.0.1:${MUSE_INTERNAL_PORT:-8002}/ready" >/dev/null 2>&1 || return 1
  curl -fsS --max-time 3 "http://127.0.0.1:${MUSE_PORT:-8001}/v1/models" >/dev/null 2>&1 || return 1
  return 0
}

STOP=0
cleanup() {
  STOP=1
  log "stopping stack"
  MUSE_SERVICE_STOP=1 "$ROOT/scripts/stop.sh" >/dev/null 2>&1 || true
  exit 0
}
trap cleanup TERM INT

log "service supervisor started (root: $ROOT)"
while [ "$STOP" -eq 0 ]; do
  log "starting stack"
  if ! "$ROOT/scripts/start.sh"; then
    log "start.sh failed; will retry"
  fi

  while [ "$STOP" -eq 0 ]; do
    if ! healthy; then
      log "health check failed; restarting stack"
      MUSE_SERVICE_STOP=1 "$ROOT/scripts/stop.sh" >/dev/null 2>&1 || true
      break
    fi
    sleep 10 &
    wait $! || true
  done

  if [ "$STOP" -eq 0 ]; then
    sleep 3 &
    wait $! || true
  fi
done
