# Install

Automated, non-interactive installer for **Muse Glimmer 1.5 30B** on Apple
Silicon with Splash.

## Requirements

Check that the host meets the following requirements:

- Apple Silicon Mac, **M3 or newer**
- macOS **26.4 or newer**
- ~24 GB free disk for the first model download and internet access on the first
  run

Check that ports `8001` and `8002` are free: `8001` is the public
OpenAI-compatible proxy (`/v1`), `8002` is the internal Splash engine. Override
with `MUSE_PORT` and `MUSE_INTERNAL_PORT` if needed.

## Install

Run the following commands:

```sh
git clone <this-repo> muse-glimmer-1.5-mac
cd muse-glimmer-1.5-mac
./scripts/install.sh
```

The installer is idempotent and can be re-run safely. It:

1. checks macOS, Apple Silicon M3+, disk space, `curl` and power source;
2. ensures Homebrew, Python 3 and **Splash >= 1.9.3** (stopping/upgrading an
   older Splash if needed);
3. creates `.env` from `.env.example` when missing;
4. registers and starts one LaunchAgent, `com.gaperton.muse-glimmer`, running
   `scripts/service_run.sh` at login with `KeepAlive`;
5. starts Splash and the proxy, downloading the model, DFlash-2 draft and vision
   projector on first run (~23 GB, into
   `~/Library/Application Support/Splash/models/`);
6. verifies `/ready`, `/v1/models` and sends a smoke chat request.

Expected tail of a successful run:

```text
[install] Stack verified.
[install] Installation complete.
[install] API:       http://127.0.0.1:8001/v1
[install] Models:    muse-glimmer-instruct, muse-glimmer-thinking
[install] Logs:      ~/.muse-glimmer-1.5-mac/logs
```

## Verify

Run `./scripts/install.sh --check` and confirm it exits `0`. Run
`./scripts/status.sh` for a readable status.

Check the endpoints directly if needed:

```sh
curl -fsS http://127.0.0.1:8002/ready
curl -fsS http://127.0.0.1:8001/v1/models
```

Confirm `/v1/models` lists both `muse-glimmer-instruct` and
`muse-glimmer-thinking`.
