# Muse Glimmer 1.5 on a Mac (Splash recipe)

A reproducible local setup for **Muse-Glimmer-1.5-30B-INT4-Q4_K** on Apple Silicon with
[Splash](https://github.com/incoai/splash) 1.9.3 (+ DFlash2) and a tiny OpenAI-compatible
profile proxy.

One Splash process loads the model **once** (~20 GB, vision enabled, 500K context) and a proxy
on `http://127.0.0.1:8001/v1` serves it under two model IDs:

| Model ID | What it is |
|---|---|
| `muse-glimmer-instruct` | Editing/cleanup: reasoning suppressed by default (`thinking_token_budget: 0` for tool-free requests); temperature preserved if sent, else 0.3 |
| `muse-glimmer-thinking` | Untouched requests -> Meta defaults (`temperature=1.0`, `reasoning_effort=xhigh`) |

> This is an independent recipe, not an official Splash or Meta project.

## Requirements

- Apple Silicon Mac, **M3 or newer**, macOS 26.4+ (tested on M5 Max, 40-core GPU, 128 GB,
  macOS 27.3).
- Homebrew, `python3`, `curl`, ~24 GB free disk and internet access on the first run.
- Keep the Mac on **AC power**: on battery with Low Power Mode, Splash dropped 3-4x in our test.

## Quick start

```sh
cd ~/GitHub/muse-glimmer-1.5-mac
./scripts/install.sh    # checks host, installs/upgrades Splash, registers the LaunchAgent, starts, verifies
./scripts/status.sh
./scripts/stop.sh       # boots out the LaunchAgent and stops the stack
```

`install.sh` registers one per-user LaunchAgent (`com.gaperton.muse-glimmer`) that
runs at login and keeps Splash + proxy alive (`KeepAlive`). Configuration lives in
`.env` (created from `.env.example`); `MUSE_IDLE_RELEASE=20m` controls when Splash
releases idle weights, and `MUSE_MODEL_INSTRUCT` / `MUSE_MODEL_THINKING` plus the
`MUSE_INSTRUCT_*` parameters configure the proxy profiles.

Full install/runbook and flags (`--check`, `--dry-run`, `--no-start`, `--no-service`): [INSTALL.md](INSTALL.md).
`./scripts/setup.sh` remains as a compatibility alias for `install.sh`.

First start downloads the model, DFlash2 draft and vision projector and can take several minutes.

## Usage

For any OpenAI-compatible client (including Hermes as a custom provider):

- **Base URL:** `http://127.0.0.1:8001/v1`
- **API key:** not required; use any dummy string if the client insists on one
- **Models:** `muse-glimmer-instruct` / `muse-glimmer-thinking`

The model itself **cannot disable thinking** — there is no native no-thinking checkpoint.
`muse-glimmer-instruct` therefore uses Splash's engine-level `thinking_token_budget: 0`
for tool-free requests (with `reasoning_effort` low by default), which gives a
non-reasoning answer; requests with `tools` keep the budget unset so tool calls still
work. Ports, context size and other settings are environment variables (`MUSE_PORT`,
`MUSE_INTERNAL_PORT`, `MUSE_MAX_CONTEXT`, ...) defined at the top of `scripts/start.sh`.

## How it works

```
client -> http://127.0.0.1:8001/v1   scripts/muse_glimmer_proxy.py  (profiles, request rewriting)
       -> http://127.0.0.1:8002      splash serve                   (one model load, no webui)
```

The proxy only rewrites request bodies; it never loads weights. Both `/v1/...` and root paths
work (`/chat/completions`, `/responses`, ...); unknown model IDs get 404; SSE streams pass
through unchanged. Per-field rewriting rules are in `scripts/muse_glimmer_proxy.py`; sampling
and reasoning details are in [docs/RESEARCH.md](docs/RESEARCH.md). Note that Meta recommends
temperature 1.0 / top_p 0.95 / top_k 64 and warns that greedy sampling loops.

## Benchmarks

Measured on M5 Max 40-core / 128 GB (macOS 27.3), Splash 1.9.3, DFlash2, 500K context:

- Translation/editing prompts: decode median **168.9 tok/s** (Instruct) / **86.1 tok/s**
  (Thinking).
- RusConTextBench `coref_anaph`, 50 items, Instruct: **96.0%** accuracy at **1.44 s/item**.

Reproduce with the stdlib-only scripts in `bench/`. RusConTextBench is not bundled, see
`data/README.md`; point the harness at the data with:

```sh
RUSCONTEXT_DATA=/path/to/coref_anaph.jsonl python3 bench/harness_anaph_splash.py 50
```

Fuller tables, caveats and comparisons (oMLX, Gemma): [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md).

## Troubleshooting

- **Suddenly 3-4x slower**: check `pmset -g batt` — on battery with Low Power Mode the GPU/ANE
  are throttled; plug in AC. Also check `thermal_state` via `curl http://127.0.0.1:8002/status`.
- **First request after a pause is slow (~7.5 s)**: Splash releases weights after 10 min idle
  and restores them. This is normal.
- **`splash: command not found`**: `brew install incoai/tap/splash`.

## Credits / license

- Model: [Meta Muse Glimmer 1.5 30B](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF)
  (Apache 2.0; includes Meta's assistant drafter for DFlash2).
- Engine: [Splash 1.9.3](https://github.com/incoai/splash) by Inco AI (Apache 2.0).
- Benchmark data: [RusConTextBench](https://huggingface.co/datasets/askatasuna/RusConTextBench).

Licensed under the **MIT + NO CLAUDE License (MITNC-1.0)** — an MIT-style license that excludes
Anthropic, PBC and its affiliates from all permissions. Source-available, **not OSI open
source**. See [LICENSE](LICENSE). Copyright (c) 2026 Vlad Balin (gaperton).
