#!/usr/bin/env bash
# Unregister the Muse Glimmer LaunchAgent. Does not delete models or .env.
set -euo pipefail

SERVICE_LABEL="com.gaperton.muse-glimmer"
PLIST="$HOME/Library/LaunchAgents/$SERVICE_LABEL.plist"
DOMAIN="gui/$(id -u)"

if launchctl print "$DOMAIN/$SERVICE_LABEL" >/dev/null 2>&1; then
  launchctl bootout "$DOMAIN/$SERVICE_LABEL" 2>/dev/null || true
  echo "service: booted out $SERVICE_LABEL"
else
  echo "service: not loaded"
fi
if [ -f "$PLIST" ]; then
  rm -f "$PLIST"
  echo "service: removed $PLIST"
fi
