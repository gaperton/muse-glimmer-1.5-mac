#!/usr/bin/env bash
# Start one Splash Muse-Glimmer 1.5 process plus the two-profile proxy.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi
SPLASH_BIN="${SPLASH_BIN:-$(command -v splash || true)}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
PORT_PUBLIC="${MUSE_PORT:-8001}"
PORT_INTERNAL="${MUSE_INTERNAL_PORT:-8002}"
MODEL="${MUSE_SPLASH_MODEL:-meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K}"
SERVED_NAME="${MUSE_SPLASH_NAME:-muse-glimmer}"
MODEL_INSTRUCT="${MUSE_MODEL_INSTRUCT:-muse-glimmer-instruct}"
MODEL_THINKING="${MUSE_MODEL_THINKING:-muse-glimmer-thinking}"
MAX_CONTEXT="${MUSE_MAX_CONTEXT:-500K}"
IDLE_RELEASE="${MUSE_IDLE_RELEASE:-20m}"
PROXY_CONTEXT="${MUSE_PROXY_CONTEXT:-512000}"
STATE_DIR="${MUSE_STATE_DIR:-$HOME/.muse-glimmer-1.5-mac}"
LOG_DIR="$STATE_DIR/logs"
RUN_DIR="$STATE_DIR/run"
mkdir -p "$LOG_DIR" "$RUN_DIR"

if [[ -z "$SPLASH_BIN" || ! -x "$SPLASH_BIN" ]]; then
  echo "ERROR: splash not found. Run scripts/setup.sh or: brew install incoai/tap/splash" >&2
  exit 1
fi

wait_http() {
  local url="$1" tries="${2:-1800}"
  local i
  for ((i = 0; i < tries; i++)); do
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

read_pid() {
  local file="$1"
  [[ -f "$file" ]] && cat "$file" 2>/dev/null || true
}

# Splash: reuse an existing one started by this script.
SPLASH_PID_FILE="$RUN_DIR/splash.pid"
PROXY_PID_FILE="$RUN_DIR/proxy.pid"
SPLASH_PID="$(read_pid "$SPLASH_PID_FILE")"
if [[ -n "$SPLASH_PID" ]] && kill -0 "$SPLASH_PID" 2>/dev/null && curl -fsS --max-time 2 "http://127.0.0.1:${PORT_INTERNAL}/ready" >/dev/null 2>&1; then
  echo "Splash already running (pid $SPLASH_PID) on 127.0.0.1:${PORT_INTERNAL}"
else
  if lsof -nP -iTCP:"${PORT_INTERNAL}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ERROR: port ${PORT_INTERNAL} is already in use by another process." >&2
    lsof -nP -iTCP:"${PORT_INTERNAL}" -sTCP:LISTEN >&2 || true
    exit 1
  fi
  echo "Starting Splash on 127.0.0.1:${PORT_INTERNAL} (first run downloads the model, draft and vision projector)..."
  "$PYTHON_BIN" "$ROOT/scripts/launch_detached.py" "$LOG_DIR/splash.log" "$SPLASH_PID_FILE" \
    "$SPLASH_BIN" serve \
    --model "$MODEL" \
    --port "$PORT_INTERNAL" \
    --host 127.0.0.1 \
    --served-model-name "$SERVED_NAME" \
    --no-webui \
    --max-context "$MAX_CONTEXT" \
    --idle-release "$IDLE_RELEASE" >/dev/null
  if ! wait_http "http://127.0.0.1:${PORT_INTERNAL}/ready" 2400; then
    echo "ERROR: Splash did not become ready. Last log lines:" >&2
    tail -40 "$LOG_DIR/splash.log" >&2 || true
    exit 1
  fi
fi

# Proxy: expose two model IDs over one loaded model.
PROXY_PID="$(read_pid "$PROXY_PID_FILE")"
if [[ -n "$PROXY_PID" ]] && kill -0 "$PROXY_PID" 2>/dev/null && curl -fsS --max-time 2 "http://127.0.0.1:${PORT_PUBLIC}/v1/models" >/dev/null 2>&1; then
  echo "Proxy already running (pid $PROXY_PID) on 127.0.0.1:${PORT_PUBLIC}"
else
  if lsof -nP -iTCP:"${PORT_PUBLIC}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ERROR: port ${PORT_PUBLIC} is already in use by another process." >&2
    lsof -nP -iTCP:"${PORT_PUBLIC}" -sTCP:LISTEN >&2 || true
    exit 1
  fi
  MUSE_PROXY_PORT="$PORT_PUBLIC" MUSE_UPSTREAM_PORT="$PORT_INTERNAL" MUSE_CONTEXT="$PROXY_CONTEXT" \
    "$PYTHON_BIN" "$ROOT/scripts/launch_detached.py" "$LOG_DIR/proxy.log" "$PROXY_PID_FILE" \
      "$PYTHON_BIN" -u "$ROOT/scripts/muse_glimmer_proxy.py" >/dev/null
  if ! wait_http "http://127.0.0.1:${PORT_PUBLIC}/v1/models" 60; then
    echo "ERROR: proxy did not become ready. Last log lines:" >&2
    tail -40 "$LOG_DIR/proxy.log" >&2 || true
    echo "Stopping Splash because the proxy failed..." >&2
    "$ROOT/scripts/stop.sh" >/dev/null 2>&1 || true
    exit 1
  fi
fi

echo
echo "Ready:"
echo "  API:    http://127.0.0.1:${PORT_PUBLIC}/v1"
echo "  Models: ${MODEL_INSTRUCT}, ${MODEL_THINKING}"
echo "  Splash: http://127.0.0.1:${PORT_INTERNAL} (internal single-model upstream)"
echo "  Logs:   $LOG_DIR/{splash,proxy}.log"
echo "  Stop:   $ROOT/scripts/stop.sh"
