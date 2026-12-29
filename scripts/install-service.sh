#!/usr/bin/env bash
# Register one LaunchAgent that runs scripts/service_run.sh (Splash + proxy).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

SERVICE_LABEL="com.gaperton.muse-glimmer"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST="$PLIST_DIR/$SERVICE_LABEL.plist"
DOMAIN="gui/$(id -u)"
STATE_DIR="${MUSE_STATE_DIR:-$HOME/.muse-glimmer-1.5-mac}"
LOG_DIR="$STATE_DIR/logs"
WAIT_SECONDS="${MUSE_SERVICE_WAIT_SECONDS:-2400}"

mkdir -p "$PLIST_DIR" "$LOG_DIR"

log() { printf '[service-install] %s\n' "$*"; }

# Stop an existing service first (its TERM trap stops its children).
if launchctl print "$DOMAIN/$SERVICE_LABEL" >/dev/null 2>&1; then
  log "reloading existing service $SERVICE_LABEL"
  launchctl bootout "$DOMAIN/$SERVICE_LABEL" 2>/dev/null || true
  sleep 2
fi

# Stop a manually started stack so the new service starts with current .env
# settings (including MUSE_IDLE_RELEASE).
MUSE_SERVICE_STOP=1 "$ROOT/scripts/stop.sh" >/dev/null 2>&1 || true

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${SERVICE_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${ROOT}/scripts/service_run.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${ROOT}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>10</integer>
  <key>ProcessType</key>
  <string>Interactive</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>LANG</key>
    <string>en_US.UTF-8</string>
  </dict>
  <key>StandardOutPath</key>
  <string>${LOG_DIR}/service.log</string>
  <key>StandardErrorPath</key>
  <string>${LOG_DIR}/service.log</string>
</dict>
</plist>
EOF

plutil -lint "$PLIST" >/dev/null || {
  log "ERROR: generated plist is invalid: $PLIST"
  exit 1
}

launchctl bootstrap "$DOMAIN" "$PLIST" || {
  log "ERROR: launchctl bootstrap failed"
  tail -n 40 "$LOG_DIR/service.log" 2>/dev/null || true
  exit 1
}
launchctl enable "$DOMAIN/$SERVICE_LABEL" 2>/dev/null || true

log "waiting for stack (up to ${WAIT_SECONDS}s); logs: $LOG_DIR/service.log"
for ((i = 0; i < WAIT_SECONDS; i++)); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${MUSE_INTERNAL_PORT:-8002}/ready" >/dev/null 2>&1 \
     && curl -fsS --max-time 3 "http://127.0.0.1:${MUSE_PORT:-8001}/v1/models" >/dev/null 2>&1; then
    log "service is up: $SERVICE_LABEL"
    exit 0
  fi
  sleep 1
done

log "ERROR: service did not become ready in ${WAIT_SECONDS}s"
tail -n 60 "$LOG_DIR/service.log" 2>/dev/null || true
exit 1
