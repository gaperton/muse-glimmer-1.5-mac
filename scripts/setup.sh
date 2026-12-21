#!/usr/bin/env bash
# One-time setup: install Splash (if needed) and start the stack.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "ERROR: this recipe is for Apple Silicon Macs (arm64 macOS)." >&2
  exit 1
fi

if ! command -v brew >/dev/null 2>&1; then
  echo "ERROR: Homebrew is required: https://brew.sh" >&2
  exit 1
fi

if ! command -v splash >/dev/null 2>&1; then
  echo "Installing Splash (>= 1.9.0 is required for Muse Glimmer 1.5)..."
  brew install incoai/tap/splash
else
  echo "Using $(command -v splash) ($(splash --version 2>/dev/null || true))"
fi

echo "Note: Muse Glimmer 1.5 needs Splash 1.9.0 or newer."
exec "$ROOT/scripts/start.sh"
