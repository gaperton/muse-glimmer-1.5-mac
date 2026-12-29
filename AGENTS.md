# AGENTS.md

macOS-only recipe (not an app or package): runs Muse Glimmer 1.5 30B on one
Splash process and fronts it with a stdlib Python proxy exposing two model IDs.
Full stack requires Apple Silicon M3+, macOS 26.4+, and Splash >= 1.9.3 via
Homebrew. No manifest, dependency install, or CI: scripts use bash, `curl`, and
Python 3 stdlib only.

## Architecture

- Traffic flow: client -> `127.0.0.1:8001` (`scripts/muse_glimmer_proxy.py`)
  -> `127.0.0.1:8002` (`splash serve`). One loaded model; the proxy only
  rewrites request bodies and passes SSE through.
- `muse-glimmer-instruct`: reasoning suppressed by default with Splash's
  engine-level `thinking_token_budget: 0` for tool-free requests; preserves
  request `temperature` (including `0`), else `0.3`. Tool-bearing requests keep
  the budget unset because `0` breaks tool calls.
- `muse-glimmer-thinking`: request forwarded untouched to Splash/Meta defaults
  (`temperature=1.0`, `reasoning_effort=xhigh`).
- Proxy accepts both `/v1/...` and root paths (`/chat/completions`, `/responses`,
  ...); unknown model IDs return 404. Exact rewrite rules live in
  `scripts/muse_glimmer_proxy.py`; rationale and effort/budget constraints are
  in `docs/RESEARCH.md`. Note `docs/MEASUREMENTS.md` includes numbers from before
  the zero-budget Instruct default.
- Script wiring: `scripts/start.sh` launches detached Splash + proxy via
  `launch_detached.py`; `scripts/service_run.sh` is the foreground supervisor
  run by the LaunchAgent; `scripts/stop.sh` tears down the stack.

## Commands

Run from the repo root.

- Install/repair (idempotent; creates `.env` from `.env.example`, installs/
  upgrades Splash, registers LaunchAgent `com.gaperton.muse-glimmer`, verifies
  stack): `./scripts/install.sh`
- Read-only health check (exit 0 only when healthy; actually checks `/ready`,
  `/v1/models`, and sends a smoke chat unless `--no-smoke`):
  `./scripts/install.sh --check`
- Other installer flags: `--dry-run`, `--no-start`, `--no-service`,
  `--no-homebrew-install`, `--no-smoke`. `./scripts/setup.sh` is a legacy alias.
- Manual stack without LaunchAgent: `./scripts/start.sh`, `./scripts/status.sh`,
  `./scripts/stop.sh`
- Service: `./scripts/install-service.sh` (re-register and restart),
  `./scripts/uninstall-service.sh` (remove plist only; keeps `.env` and models).
- Logs: `~/.muse-glimmer-1.5-mac/logs/{service,splash,proxy}.log`; PIDs in
  `~/.muse-glimmer-1.5-mac/run/`; override base with `MUSE_STATE_DIR`.
- Smoke request:
  ```sh
  curl -fsS http://127.0.0.1:8001/v1/chat/completions \
    -H 'Content-Type: application/json' \
    -d '{"model":"muse-glimmer-instruct","messages":[{"role":"user","content":"Reply with OK."}],"max_tokens":32}'
  ```

## Configuration and gotchas

- `.env` is gitignored and sourced/exported by the install/stack scripts. After
  changing it, restart with `./scripts/install.sh` or
  `./scripts/install-service.sh`.
- `.env` names differ from the env vars the proxy reads directly: `start.sh`
  maps `MUSE_PORT` -> `MUSE_PROXY_PORT`, `MUSE_INTERNAL_PORT` ->
  `MUSE_UPSTREAM_PORT`, `MUSE_PROXY_CONTEXT` -> `MUSE_CONTEXT`. Running the
  proxy directly expects the latter names plus `MUSE_UPSTREAM_MODEL` (default
  `muse-glimmer`).
- `MUSE_INSTRUCT_REASONING_EFFORT` is validated at proxy startup against
  `minimal|low|medium|high|xhigh|max`; an invalid value exits.
- `scripts/stop.sh` boots out the LaunchAgent by default; `service_run.sh` calls
  it with `MUSE_SERVICE_STOP=1` so the supervisor's TERM trap only stops child
  processes. `stop.sh` leaves the plist intact, so the stack returns at next
  login unless `uninstall-service.sh` is run.
- `start.sh` refuses to start if ports 8001/8002 are occupied and waits up to
  2400s for Splash `/ready`. First run downloads ~23 GB (model, DFlash2 draft,
  vision projector) into `~/Library/Application Support/Splash/models/`.
- Splash releases idle weights after `MUSE_IDLE_RELEASE` (default `20m`), causing
  a slow first request after a pause; `off` keeps them resident.
- No automated test/lint suite. After script/proxy changes, restart the service
  and validate with `./scripts/install.sh --check`.
- Unless asked, do not change `.env` values, delete the Splash model cache, or
  run benchmarks. Benchmarks require AC power (battery/Low Power Mode is 3-4x
  slower).

## Benchmarks

Stdlib-only scripts appending JSONL under `results/` (gitignored).

- `python3 bench/bench_splash.py [all|warmup|prose|code|long]` (env:
  `MUSE_PROXY_URL`, `MUSE_MODEL`, `MUSE_BENCH_OUT`).
- `RUSCONTEXT_DATA=$PWD/data/RusConTextBench/coref_anaph.jsonl python3 bench/harness_anaph_splash.py 50`
  (also `--data PATH`, `--seed N`, `BENCH_OUT`). Dataset is not bundled; fetch
  with `hf download askatasuna/RusConTextBench --repo-type dataset --local-dir data/RusConTextBench`.
  The harness resumes by skipping `(file, span)` already present in the output
  file, so clear/move the output to rerun the same sample.
- `bench/harness_anaph_omlx.py` and `bench/bench_prose_compare.py` compare
  against oMLX on `http://127.0.0.1:8000`, reading `OMLX_KEY`/`BENCH_KEY` or
  `~/.omlx/settings.json`.

## Reference

- `README.md`: user overview, profile semantics, OpenWhispr setup, config keys.
- `INSTALL.md`: install runbook, options, troubleshooting, agent notes.
- `LICENSE`: MITNC-1.0 (MIT-style, excludes Anthropic PBC/affiliates; not OSI
  open source).
