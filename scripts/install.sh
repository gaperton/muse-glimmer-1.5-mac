#!/usr/bin/env bash
# Fully automated, idempotent installer for the Muse Glimmer 1.5 Splash recipe.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REQUIRED_SPLASH="1.9.3"
CHECK_ONLY=0
DRY_RUN=0
NO_START=0
NO_SMOKE=0
NO_SERVICE=0
ALLOW_BREW_INSTALL=1

log()  { printf '[install] %s\n' "$*"; }
warn() { printf '[install] WARN: %s\n' "$*" >&2; }
die()  { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: scripts/install.sh [options]

Install and start the Muse Glimmer 1.5 Splash recipe. Safe to run again.

Options:
  --check                 Read-only readiness check; exit 0 only if prerequisites
                          are met and the stack is installed and healthy.
  --dry-run               Show planned actions without changing anything.
  --no-start              Install/upgrade and exit without starting the services.
  --no-service            Do not register the LaunchAgent; start a manual stack.
  --no-homebrew-install   Do not try to install Homebrew when it is missing.
  --no-smoke              Skip the final chat smoke test.
  -h, --help              Show this help.

Environment:
  MUSE_PORT               Public proxy port (default 8001)
  MUSE_INTERNAL_PORT      Splash engine port (default 8002)
  MUSE_MAX_CONTEXT        Context size (default 500K)
  Other settings are read by scripts/start.sh and scripts/muse_glimmer_proxy.py.
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --no-start) NO_START=1 ;;
    --no-service) NO_SERVICE=1 ;;
    --no-smoke) NO_SMOKE=1 ;;
    --no-homebrew-install) ALLOW_BREW_INSTALL=0 ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $1 (use --help)" ;;
  esac
  shift
done

# Local, non-secret configuration (.env). Created from .env.example on first run.
if [ ! -f "$ROOT/.env" ]; then
  if [ "$DRY_RUN" -eq 1 ]; then
    log "DRY-RUN: would create $ROOT/.env from .env.example"
  else
    cp "$ROOT/.env.example" "$ROOT/.env"
    log "Created $ROOT/.env from .env.example"
  fi
fi
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi
MODEL_INSTRUCT="${MUSE_MODEL_INSTRUCT:-muse-glimmer-instruct}"
MODEL_THINKING="${MUSE_MODEL_THINKING:-muse-glimmer-thinking}"

ver_ge() {
  # Numeric dotted version compare: ver_ge 1.9.3 1.9.0 -> success
  awk -v a="$1" -v b="$2" 'BEGIN {
    na = split(a, x, "."); nb = split(b, y, ".");
    for (i = 1; i <= 3; i++) {
      xv = (i <= na ? x[i] + 0 : 0); yv = (i <= nb ? y[i] + 0 : 0);
      if (xv < yv) exit 1;
      if (xv > yv) exit 0;
    }
    exit 0;
  }'
}

splash_version() {
  splash --version 2>/dev/null | awk 'NR == 1 {print $2}' | head -n 1
}

check_host() {
  [ "$(uname -s)" = "Darwin" ] || die "This recipe requires macOS (Darwin)."
  [ "$(uname -m)" = "arm64" ] || die "This recipe requires Apple Silicon (arm64)."

  local macver major minor
  macver="$(sw_vers -productVersion)"
  major="${macver%%.*}"
  minor="${macver#*.}"; minor="${minor%%.*}"
  if [ "$major" -lt 26 ] || { [ "$major" -eq 26 ] && [ "$minor" -lt 4 ]; }; then
    die "macOS 26.4 or newer is required (found $macver)."
  fi

  local cpu mnum
  cpu="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || true)"
  if [[ "$cpu" =~ Apple\ M([0-9]+) ]]; then
    mnum="${BASH_REMATCH[1]}"
    [ "$mnum" -ge 3 ] || die "Apple M3 or newer is required (found: $cpu)."
  else
    warn "Could not verify Apple M3+ from CPU string: ${cpu:-unknown}"
  fi

  command -v curl >/dev/null 2>&1 || die "curl is required."

  local model_dir free_gb need_gb
  model_dir="$HOME/Library/Application Support/Splash/models/meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K"
  if [ -e "$model_dir" ]; then need_gb=2; else need_gb=24; fi
  free_gb="$(df -g "$HOME" | awk 'NR == 2 {print $4}')"
  if [ "${free_gb:-0}" -lt "$need_gb" ]; then
    die "Not enough free disk space: need ${need_gb} GB, have ${free_gb:-0} GB."
  fi

  if ! pmset -g batt 2>/dev/null | head -n 1 | grep -q "AC Power"; then
    warn "On battery power: Splash can be 3-4x slower. Use AC power for installation and inference."
  fi
  log "Host check OK: macOS $macver, ${cpu:-unknown}, ${free_gb} GB free."
}

ensure_brew() {
  export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:$PATH"
  if command -v brew >/dev/null 2>&1; then
    log "Homebrew: $(brew --version | head -n 1)"
    return 0
  fi
  if [ "$CHECK_ONLY" -eq 1 ]; then
    die "Homebrew is not installed. Install it from https://brew.sh, then re-run."
  fi
  if [ "$ALLOW_BREW_INSTALL" -ne 1 ]; then
    die "Homebrew is missing and --no-homebrew-install was passed."
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    log "DRY-RUN: would install Homebrew from https://brew.sh"
    return 1
  fi
  log "Installing Homebrew (non-interactive; may ask for an administrator password)..."
  NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" \
    || die "Homebrew installation failed. Install it from https://brew.sh and re-run."
  export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:$PATH"
  command -v brew >/dev/null 2>&1 || die "Homebrew installed but brew is not on PATH."
}

ensure_python() {
  command -v python3 >/dev/null 2>&1 && return 0
  if [ "$CHECK_ONLY" -eq 1 ]; then die "python3 is required."; fi
  if [ "$DRY_RUN" -eq 1 ]; then log "DRY-RUN: would run: brew install python"; return 0; fi
  log "Installing Python 3..."
  brew install python || die "Could not install python3."
  command -v python3 >/dev/null 2>&1 || die "python3 is still not available after install."
}

ensure_splash() {
  local cur=""
  if command -v splash >/dev/null 2>&1; then cur="$(splash_version || true)"; fi

  if [ -n "$cur" ] && ver_ge "$cur" "$REQUIRED_SPLASH"; then
    log "Splash $cur OK (required >= $REQUIRED_SPLASH)."
    return 0
  fi

  if [ "$CHECK_ONLY" -eq 1 ]; then
    die "Splash >= $REQUIRED_SPLASH is required (found: ${cur:-not installed})."
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    if [ -n "$cur" ]; then log "DRY-RUN: would stop Splash and run: brew upgrade splash (found $cur)";
    else log "DRY-RUN: would run: brew install incoai/tap/splash"; fi
    return 0
  fi

  if [ -n "$cur" ]; then
    log "Upgrading Splash $cur -> >= $REQUIRED_SPLASH..."
    "$ROOT/scripts/stop.sh" >/dev/null 2>&1 || true
    brew upgrade splash || true
  else
    log "Installing Splash (incoai/tap/splash)..."
    brew install incoai/tap/splash || die "Could not install Splash."
  fi

  cur="$(splash_version || true)"
  ver_ge "$cur" "$REQUIRED_SPLASH" || die "Splash upgrade did not reach >= $REQUIRED_SPLASH (found: ${cur:-none})."
  log "Splash $cur installed."
}

stack_running() {
  curl -fsS --max-time 3 "http://127.0.0.1:${MUSE_INTERNAL_PORT:-8002}/ready" 2>/dev/null | grep -q '"status"[[:space:]]*:[[:space:]]*"ready"'
}

verify_stack() {
  local pub="${MUSE_PORT:-8001}" internal="${MUSE_INTERNAL_PORT:-8002}"
  curl -fsS --max-time 5 "http://127.0.0.1:${internal}/ready" | grep -q '"status"[[:space:]]*:[[:space:]]*"ready"' \
    || die "Splash is not ready on :${internal}."
  local models
  models="$(curl -fsS --max-time 5 "http://127.0.0.1:${pub}/v1/models")" \
    || die "Proxy is not answering on :${pub}."
  printf '%s' "$models" | grep -q "$MODEL_INSTRUCT" || die "Proxy model list is missing $MODEL_INSTRUCT."
  printf '%s' "$models" | grep -q "$MODEL_THINKING" || die "Proxy model list is missing $MODEL_THINKING."

  if [ "$NO_SMOKE" -eq 1 ]; then
    log "Stack verified (smoke test skipped)."
    return 0
  fi

  local body response
  body="{\"model\":\"${MODEL_INSTRUCT}\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word OK.\"}],\"max_tokens\":32}"
  response="$(curl -fsS --max-time 120 "http://127.0.0.1:${pub}/v1/chat/completions" \
    -H 'Content-Type: application/json' -d "$body")" || die "Smoke chat request failed."
  python3 - "$response" <<'PY' || die "Smoke chat response was not usable."
import json, sys
try:
    data = json.loads(sys.argv[1])
    msg = data["choices"][0]["message"]
    content = (msg.get("content") or "").strip()
    if not content:
        raise RuntimeError("empty content")
except Exception as exc:
    print(f"[install] smoke parse error: {exc}", file=sys.stderr)
    print(sys.argv[1][:500], file=sys.stderr)
    sys.exit(1)
print(f"[install] smoke response: {content!r}")
PY
  log "Stack verified."
}

log "Muse Glimmer 1.5 installer (root: $ROOT)"
check_host
ensure_brew || { [ "$DRY_RUN" -eq 1 ] && { log "DRY-RUN complete; Homebrew and later steps are planned."; exit 0; } || exit 1; }
ensure_python
ensure_splash

if [ "$NO_START" -eq 1 ]; then
  log "Install/upgrade complete (--no-start); services were not started."
  exit 0
fi

if [ "$DRY_RUN" -eq 1 ]; then
  if [ "$NO_SERVICE" -eq 0 ]; then
    log "DRY-RUN: would run: $ROOT/scripts/install-service.sh (LaunchAgent)"
  else
    log "DRY-RUN: would run: $ROOT/scripts/start.sh"
  fi
  log "DRY-RUN complete; no changes made."
  exit 0
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
  verify_stack
  if launchctl print "gui/$(id -u)/com.gaperton.muse-glimmer" >/dev/null 2>&1; then
    log "service: LaunchAgent loaded (com.gaperton.muse-glimmer)"
  else
    log "service: LaunchAgent not loaded (run scripts/install-service.sh)"
  fi
  log "CHECK OK"
  exit 0
fi

if [ "$NO_SERVICE" -eq 0 ]; then
  "$ROOT/scripts/install-service.sh"
else
  "$ROOT/scripts/start.sh"
fi
verify_stack
log "Installation complete."
log "Service:   LaunchAgent $([[ "$NO_SERVICE" -eq 0 ]] && echo 'com.gaperton.muse-glimmer (run at login, KeepAlive)' || echo 'not registered (--no-service)')"
log "API:       http://127.0.0.1:${MUSE_PORT:-8001}/v1"
log "Models:    ${MODEL_INSTRUCT}, ${MODEL_THINKING}"
log "Idle:      MUSE_IDLE_RELEASE=${MUSE_IDLE_RELEASE:-20m} (config: $ROOT/.env)"
log "Logs:      ${MUSE_STATE_DIR:-$HOME/.muse-glimmer-1.5-mac}/logs"
log "Status:    $ROOT/scripts/status.sh"
log "Stop:      $ROOT/scripts/stop.sh"
