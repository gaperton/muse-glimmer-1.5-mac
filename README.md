# Muse Glimmer 1.5 on a Mac (Splash recipe)

This repository is a recipe for running **Muse Glimmer 1.5 30B locally on a Mac**,
tuned for speed, with a dedicated low-latency mode `muse-glimmer-instruct` for text editing, corrections and translation. It exposes an
OpenAI-compatible endpoint at `http://127.0.0.1:8001/v1`.

Text editing and translation need fast responses, but Glimmer always reasons
before answering and has no real off switch. The proxy in this recipe works
around that limit: for `muse-glimmer-instruct` it forces `low` reasoning effort
and a zero thinking budget by default, while `muse-glimmer-thinking` keeps the
normal behavior.

> This is an independent recipe, not an official Splash or Meta project.

## How to install

### Requirements

- Apple Silicon Mac, **M3 or newer**, macOS 26.4+ (tested on M5 Max, 40-core GPU,
  128 GB, macOS 27.3).
- Homebrew, `curl`, `python3` (installed by the installer if missing), ~24 GB free
  disk and internet access on the first run.
- **AC power recommended**: on battery with Low Power Mode, Splash dropped 3–4× in
  testing.

### Copy this prompt and give it to your agent

```text
Read [INSTALL.md](https://raw.githubusercontent.com/gaperton/muse-glimmer-1.5-mac/refs/heads/main/INSTALL.md) and follow it exactly.
```

### Install manually

```sh
git clone https://github.com/gaperton/muse-glimmer-1.5-mac.git
cd muse-glimmer-1.5-mac
./scripts/install.sh
```

The installer is idempotent. It checks the host, installs/upgrades Splash to
>= 1.9.3, creates `.env` from `.env.example` when missing, registers and starts
one per-user LaunchAgent (`com.gaperton.muse-glimmer`, runs at login, `KeepAlive`),
verifies `/ready`, `/v1/models` and a smoke chat request. First start downloads
the model, DFlash2 draft and vision projector and can take several minutes.

Check the running stack with `./scripts/status.sh` and stop it with
`./scripts/stop.sh`. Logs live in `~/.muse-glimmer-1.5-mac/logs/`. Use
`./scripts/uninstall-service.sh` to remove the LaunchAgent permanently.

Full options, troubleshooting and uninstall: [INSTALL.md](INSTALL.md).

## How it works

Splash runs the model on `127.0.0.1:8002`. A small proxy in front of it listens
on `127.0.0.1:8001`, rewrites requests, and forwards them to Splash.

The proxy exports two profiles while the model behind them stays the same:

- `muse-glimmer-instruct` — for editing, cleanup, translation and light chat.
  It keeps responses fast by defaulting to `low` reasoning effort and a zero
  thinking budget for requests without tools.
- `muse-glimmer-thinking` — for reasoning-heavy work and agents. Requests pass
  through untouched.

Both profile IDs and the Instruct defaults can be changed in `.env`. Exact
rewriting rules are in `scripts/muse_glimmer_proxy.py`.

## Configure OpenWhispr

[OpenWhispr](https://openwhispr.com) is an open-source voice-to-text app for
macOS, Windows, and Linux. It turns speech into text and offers AI features such
as dictation cleanup, translation, note formatting, chat, and a voice assistant;
those features can use a self-hosted OpenAI-compatible model. This recipe gives
you such a model at `http://127.0.0.1:8001/v1` — use `muse-glimmer-instruct`,
which keeps cleanup, editing, and translation fast.

Open **Settings → AI Models → Language Model**. For each mode — **Dictation
Cleanup**, **Voice Assistant**, **Note Formatting**, **Chat**, and
**Translation** — choose **Self-Hosted**, set the remote URL to
`http://127.0.0.1:8001/v1`, and enter `muse-glimmer-instruct` as the model.
No API key is required. Disable thinking output.

## Configuration (`.env`)

`.env` is local (gitignored) and is created from [.env.example](.env.example).
Defaults:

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

## Benchmarks

Measured on M5 Max 40-core / 128 GB (macOS 27.3), Splash 1.9.3, DFlash2, 500K
context:

- Translation/editing prompts: decode median **168.9 tok/s** (Instruct) / **86.1
  tok/s** (Thinking).
- RusConTextBench `coref_anaph`, 50 items, Instruct: **96.0%** accuracy at
  **1.44 s/item**.

Reproduce with the stdlib-only scripts in `bench/`. RusConTextBench is not
bundled; see `data/README.md` and point the harness at the data:

```sh
RUSCONTEXT_DATA=/path/to/coref_anaph.jsonl python3 bench/harness_anaph_splash.py 50
```

Fuller tables, caveats and comparisons (oMLX, Gemma):
[docs/MEASUREMENTS.md](docs/MEASUREMENTS.md). Note that older measurement tables
predate the zero-budget Instruct default.

## Troubleshooting

- **Suddenly 3–4× slower**: check `pmset -g batt` — on battery with Low Power
  Mode the GPU/ANE are throttled; plug in AC. Also check `thermal_state` via
  `curl http://127.0.0.1:8002/status`.
- **First request after a pause is slow**: Splash released idle weights after
  `MUSE_IDLE_RELEASE` (default 20m). Set `MUSE_IDLE_RELEASE=off` in `.env` to keep
  them resident.

## Credits / license

- Model: [Meta Muse Glimmer 1.5 30B](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF)
  (Apache 2.0; includes Meta's assistant drafter for DFlash2).
- Engine: [Splash 1.9.3](https://github.com/incoai/splash) by Inco AI (Apache 2.0).

Licensed under the **MIT + NO CLAUDE License (MITNC-1.0)** — an MIT-style license that excludes
Anthropic, PBC and its affiliates from all permissions. Source-available, **not OSI open
source**. See [LICENSE](LICENSE). Copyright (c) 2026 Vlad Balin (gaperton).
