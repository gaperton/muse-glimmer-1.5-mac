# Install

This is the automated install and runbook for **Muse Glimmer 1.5 30B** on
Apple Silicon with Splash and the two-profile proxy. It is written for both
people and agents: every step is a non-interactive command, and success is
checked by the installer.

## Requirements

- Apple Silicon Mac, **M3 or newer** (M3/M4/M5 family)
- macOS **26.4 or newer**
- Homebrew (the installer can install it when missing; see
  `--no-homebrew-install` to forbid that)
- `curl`, `python3` (installed through Homebrew if missing), ~24 GB free disk
  for the first model download
- Internet access on the first run
- **AC power recommended**: Splash can be 3-4x slower on battery / Low Power
  Mode

Ports used:

| Port | Service |
|---:|---|
| `8001` | public OpenAI-compatible proxy (`/v1`) |
| `8002` | internal Splash engine |

Override with `MUSE_PORT` and `MUSE_INTERNAL_PORT` if needed.

## One-command install

```sh
git clone <this-repo> muse-glimmer-1.5-mac
cd muse-glimmer-1.5-mac
./scripts/install.sh
```

The installer is idempotent and can be re-run safely. It:

1. checks macOS, Apple Silicon M3+, disk space, `curl`, power source;
2. ensures Homebrew, Python 3 and **Splash >= 1.9.3** (stops/upgrades an older
   Splash if needed);
3. creates `.env` from `.env.example` when missing (`MUSE_IDLE_RELEASE=20m` by
   default);
4. registers one per-user LaunchAgent (`com.gaperton.muse-glimmer`) that runs
   `scripts/service_run.sh` at login and keeps Splash + proxy alive
   (`KeepAlive`) — use `--no-service` to skip this and start manually instead;
5. starts Splash and the profile proxy; downloads the model, DFlash-2 draft and
   vision projector on first run (first start can take several minutes);
6. verifies `/ready`, `/v1/models` and sends a smoke chat request;
7. prints the API URL and log locations.

Expected tail of a successful run:

```text
[install] Stack verified.
[install] Installation complete.
[install] API:       http://127.0.0.1:8001/v1
[install] Models:    muse-glimmer-instruct, muse-glimmer-thinking
[install] Logs:      ~/.muse-glimmer-1.5-mac/logs
```

First run downloads roughly 23 GB (model + draft + vision projector) into the
Splash model store under `~/Library/Application Support/Splash/models/`.

## Verify at any time

```sh
./scripts/install.sh --check     # exit 0 only if installed and healthy
./scripts/status.sh              # human-readable status
curl -fsS http://127.0.0.1:8002/ready
curl -fsS http://127.0.0.1:8001/v1/models
```

Manual smoke request:

```sh
curl -fsS http://127.0.0.1:8001/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"muse-glimmer-instruct","messages":[{"role":"user","content":"Reply with OK."}],"max_tokens":32}'
```

## Options

```text
./scripts/install.sh [options]

--check                 Read-only readiness check; exit 0 only when prerequisites
                        are met and the stack is installed and healthy.
--dry-run               Show planned actions without changing anything.
--no-start              Install/upgrade and exit without starting the services.
--no-service            Do not register the LaunchAgent; start a manual stack.
--no-homebrew-install   Do not try to install Homebrew when missing.
--no-smoke              Skip the final chat smoke test.
-h, --help              Show help.
```

Examples:

```sh
./scripts/install.sh --check
./scripts/install.sh --dry-run
./scripts/install.sh --no-start
./scripts/install.sh --no-service
./scripts/setup.sh          # legacy alias for scripts/install.sh
```

## Service and configuration

The default install registers one LaunchAgent:

```text
~/Library/LaunchAgents/com.gaperton.muse-glimmer.plist
```

It runs `scripts/service_run.sh` at login, keeps Splash and the proxy alive
(`KeepAlive`), restarts them after failures, and logs to
`~/.muse-glimmer-1.5-mac/logs/service.log`. Only one service is registered for
both processes.

Configuration lives in `.env` (created from `.env.example`):

```dotenv
MUSE_PORT=8001
MUSE_INTERNAL_PORT=8002
MUSE_MODEL_INSTRUCT=muse-glimmer-instruct
MUSE_MODEL_THINKING=muse-glimmer-thinking
MUSE_INSTRUCT_TEMPERATURE=0.3
MUSE_INSTRUCT_TOP_P=0.95
MUSE_INSTRUCT_TOP_K=64
MUSE_INSTRUCT_REASONING_EFFORT=low
MUSE_INSTRUCT_THINKING_BUDGET=0
MUSE_IDLE_RELEASE=20m
MUSE_MAX_CONTEXT=500K
MUSE_PROXY_CONTEXT=512000
```

`MUSE_MODEL_INSTRUCT` / `MUSE_MODEL_THINKING` are the two model IDs exposed by the
proxy. `MUSE_INSTRUCT_*` values configure the Instruct profile:
`MUSE_INSTRUCT_TEMPERATURE` is used only when the request does not send its own
temperature; `MUSE_INSTRUCT_REASONING_EFFORT` is the default effort when the
request does not choose one; `MUSE_INSTRUCT_THINKING_BUDGET` is the engine-level
reasoning cap for tool-free requests (`0` = no reasoning).

`MUSE_IDLE_RELEASE` is passed to Splash as `--idle-release`; `20m` means weights
are released after 20 minutes of inactivity, `off` keeps them resident. Re-run
`./scripts/install.sh` (or restart the service) after changing `.env`.

Service commands:

```sh
./scripts/status.sh
./scripts/stop.sh                 # bootout the LaunchAgent and stop the stack
./scripts/install-service.sh      # (re)register and start the LaunchAgent
./scripts/uninstall-service.sh    # remove the LaunchAgent plist
launchctl print gui/$(id -u)/com.gaperton.muse-glimmer
```

## Agent / automation notes

- Run `./scripts/install.sh --check` first. Non-zero means something needs to be
  installed or repaired; read the `[install] ERROR:` line.
- Run `./scripts/install.sh` to install/repair. It never asks questions; the only
  case that can require an administrator password is Homebrew's own installer
  when Homebrew is missing (use `--no-homebrew-install` to forbid that and
  install Homebrew separately).
- Do not pipe arbitrary remote scripts. The only network installer the script
  may invoke is Homebrew's official installer when `brew` is absent.
- Do not run inference on battery for benchmarks; AC power is part of the
  benchmark protocol.
- Exit codes: `0` success, non-zero means the printed `[install] ERROR:` is the
  next action. Logs: `~/.muse-glimmer-1.5-mac/logs/{splash,proxy}.log`.

## API

After installation:

- Base URL: `http://127.0.0.1:8001/v1`
- API key: not required (use any dummy string if a client requires one)
- Models:
  - `muse-glimmer-instruct` — default reasoning-suppressed profile
  - `muse-glimmer-thinking` — untouched Splash/Meta defaults (`xhigh`)

The model itself cannot turn reasoning off; `muse-glimmer-instruct` uses
Splash's engine-level `thinking_token_budget: 0` for tool-free requests and
keeps a small reasoning budget when `tools` are declared so tool calling keeps
working. Temperature is preserved when supplied, otherwise defaults to `0.3`.
See `README.md` and `scripts/muse_glimmer_proxy.py` for the exact rules.

## Troubleshooting

| Symptom | Check / action |
|---|---|
| `Homebrew is not installed` | Install from https://brew.sh, or remove `--no-homebrew-install` |
| `Splash >= 1.9.3 is required` | Re-run `./scripts/install.sh`; it upgrades Splash |
| `Not enough free disk space` | Free at least 24 GB before the first model download |
| `Host check` fails on macOS/CPU | Needs Apple Silicon M3+ and macOS 26.4+ |
| Splash not ready | `tail -n 80 ~/.muse-glimmer-1.5-mac/logs/splash.log` |
| Proxy not answering | `tail -n 80 ~/.muse-glimmer-1.5-mac/logs/proxy.log` |
| Service not running | `tail -n 80 ~/.muse-glimmer-1.5-mac/logs/service.log`; `launchctl print gui/$(id -u)/com.gaperton.muse-glimmer` |
| First response after a pause is slow | Splash released idle weights after `MUSE_IDLE_RELEASE` (default 20m); this is normal. Set `off` in `.env` to keep them resident |
| Slow (3-4x) on battery | Plug into AC power; check `curl :8002/status` for `thermal_state` |
| Port already in use | `lsof -nP -iTCP:8001 -iTCP:8002 -sTCP:LISTEN`, then stop the owner or set `MUSE_PORT` / `MUSE_INTERNAL_PORT` |

Logs:

```text
~/.muse-glimmer-1.5-mac/logs/splash.log
~/.muse-glimmer-1.5-mac/logs/proxy.log
```

## Stop / remove

```sh
./scripts/stop.sh                 # bootout the LaunchAgent and stop the stack
./scripts/uninstall-service.sh    # remove the LaunchAgent plist permanently
brew uninstall splash             # optional: remove the engine
```

Without `uninstall-service.sh`, the LaunchAgent plist remains and starts the
stack again at the next login.

The model cache lives under `~/Library/Application Support/Splash/models/`
(about 23 GB) and is shared by Splash; delete only if you no longer need any
Splash model. The run state and logs live under `~/.muse-glimmer-1.5-mac/`.
