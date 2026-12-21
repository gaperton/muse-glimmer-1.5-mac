# Muse Glimmer 1.5 on a Mac (Splash recipe)

A reproducible local setup for **Muse-Glimmer-1.5-30B-INT4-Q4_K** on Apple Silicon with
[Splash](https://github.com/incoai/splash) 1.9.0 (+ DFlash2) and a tiny OpenAI-compatible
profile proxy.

One Splash process loads the model **once** and serves two model IDs:

| Model ID | What it is |
|---|---|
| `muse-glimmer-instruct` | Lower-temperature, low-reasoning profile for translation/editing: `temperature=0.3`, `top_p=0.95`, `top_k=64`, `reasoning_effort=low` forced by the proxy |
| `muse-glimmer-thinking` | Untouched request -> Meta defaults: `temperature=1.0`, `top_p=0.95`, `top_k=64`, `reasoning_effort=xhigh` |

The model is loaded once (~20 GB), vision is enabled, context is **500K (512,000 tokens)** and
the public endpoint is `http://127.0.0.1:8001/v1`.

> This is an independent recipe, not an official Splash or Meta project.

## Requirements

- Apple Silicon Mac (Splash 1.9.0 requires an **M3 or newer** and macOS 26.4+; tested on M5 Max,
  40-core GPU, 128 GB, macOS 27.3).
- Homebrew, `python3`, `curl`.
- ~24 GB free disk on first run: 15.69 GB target GGUF + 5.54 GB draft assistant + 1.66 GB vision
  projector.
- Keep the Mac on **AC power**. With macOS **Low Power Mode on battery**, Splash decode/prefill
  dropped 3-4x in our test (84-208 -> 17-35 tok/s) even though the server was healthy.
- Internet access on the first start; Splash downloads and installs the model, its DFlash2 draft
  and the vision projector.

## Quick start

```sh
cd ~/GitHub/muse-glimmer-1.5-mac
./scripts/setup.sh
```

`setup.sh` installs Splash from `incoai/tap` if it is missing and calls `scripts/start.sh`.
First start can take several minutes (download + warm-up). Follow progress in:

```sh
tail -f ~/.muse-glimmer-1.5-mac/logs/splash.log
```

Check and stop:

```sh
./scripts/status.sh
./scripts/stop.sh
```

Manual equivalent:

```sh
brew install incoai/tap/splash     # version >= 1.9.0 is required for Muse Glimmer 1.5
./scripts/start.sh
```

## What gets started

```
client / Hermes / curl
        |
        v
http://127.0.0.1:8001/v1          scripts/muse_glimmer_proxy.py  (profiles)
        |
        v
http://127.0.0.1:8002             splash serve (one model load)
   meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K
   + meta-models/Muse-Glimmer-1.5-30B-assistant (DFlash2 draft, auto)
   + vision projector
```

- Splash runs with: `--model meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K
  --served-model-name muse-glimmer --max-context 500K --no-webui` on `127.0.0.1:8002`.
- The proxy binds `127.0.0.1:8001` and exposes exactly two model IDs. It only rewrites request
  bodies; it never loads weights.
- Both `/v1/...` and root paths work (`/v1/chat/completions` and `/chat/completions`, likewise
  `/responses`, `/completions`, `/messages`). This matters for clients such as Hermes that probe
  `/models` at the root and then POST to the same base.
- Default public port `8001`, internal `8002`. Override with `MUSE_PORT` and
  `MUSE_INTERNAL_PORT`; keep `MUSE_PROXY_CONTEXT=512000` in sync with `MUSE_MAX_CONTEXT=500K`.

## Using it

```sh
curl -s http://127.0.0.1:8001/v1/models | python3 -m json.tool
```

```sh
curl -s http://127.0.0.1:8001/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "muse-glimmer-instruct",
    "messages": [{"role": "user", "content": "Translate into English: Доброе утро."}],
    "max_tokens": 512
  }'
```

For an OpenAI-compatible client (including Hermes as a custom provider):

- **Base URL:** `http://127.0.0.1:8001/v1` (or `http://127.0.0.1:8001` — both work now)
- **API key:** none required; some clients want a non-empty value, use any dummy string
- **Models:** enable model discovery, or enter `muse-glimmer-instruct` /
  `muse-glimmer-thinking` manually.

Use `muse-glimmer-instruct` for translation/editing; use `muse-glimmer-thinking` when you want
Muse's default (xhigh) reasoning. The model **cannot fully disable thinking** — there is no
native "Instruct / no-thinking" checkpoint. "Instruct" here means low reasoning effort and lower
temperature.

## Profiles and request rewriting

`scripts/muse_glimmer_proxy.py`:

| Request field | `muse-glimmer-instruct` | `muse-glimmer-thinking` |
|---|---|---|
| `temperature` | forced `0.3` | untouched; omitted -> 1.0 |
| `top_p` / `top_k` | forced `0.95` / `64` | untouched; omitted -> 0.95 / 64 |
| `reasoning_effort` (Chat/Completions) | forced `low` | untouched; omitted -> xhigh |
| `reasoning.effort` (Responses) | forced `low` | untouched |
| `output_config.effort` + adaptive thinking (Messages) | forced `low` | untouched |
| `chat_template_kwargs.enable_thinking` | removed | untouched |
| `model` | upstream `muse-glimmer` | upstream `muse-glimmer` |

- Model IDs other than the two above return 404.
- The proxy streams SSE responses through unchanged (including Splash `timings` and `usage`).
- Optional hard thinking budget: Splash supports `thinking_token_budget`; the proxy does not set
  it. Our measurements without a budget: mean **158.4** reasoning tokens, median **153.5**, p90
  **214**, max **288** on 50 RusConTextBench anaphora items; only 2/50 exceeded 256. A budget of
  256 would rarely cut anything.
- A request-level `thinking_token_budget` is forwarded by the proxy (Clients using the
  Instruct profile can set their own; this is not enforced server-side by this recipe).
- In `muse-glimmer-instruct` the proxy overwrites client temperature/effort, but the Muse
  template gives a system-prompt `Reasoning strength: N.` line precedence over `reasoning_effort`.
  For trusted clients this is fine; for a hard guarantee use a request-rewriting proxy or keep
  prompts controlled.

### Configuration environment variables

| Variable | Default | Purpose |
|---|---:|---|
| `MUSE_PORT` | `8001` | public proxy port |
| `MUSE_INTERNAL_PORT` | `8002` | internal Splash port |
| `MUSE_MAX_CONTEXT` | `500K` | Splash context flag (`500K` = 512,000 tokens) |
| `MUSE_PROXY_CONTEXT` | `512000` | context advertised in `/v1/models` |
| `MUSE_INSTRUCT_TEMPERATURE` | `0.3` | Instruct temperature |
| `MUSE_SPLASH_MODEL` | `meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K` | Splash model |
| `MUSE_SPLASH_NAME` | `muse-glimmer` | upstream served-model name |
| `MUSE_STATE_DIR` | `~/.muse-glimmer-1.5-mac` | logs/pid files |
| `SPLASH_BIN` | `command -v splash` | Splash executable |
| `PYTHON_BIN` | `python3` | Python for the proxy/launcher |

## Temperature and reasoning notes

- Meta's recommended Muse Glimmer 1.5 sampling is **temperature 1.0, top_p 0.95, top_k 64**;
  Meta warn that greedy / temperature 0 loops. Splash accepts temperature 0-2 and clamps
  nonzero values below 0.01 to 0.01.
- Community reports and benchmarks commonly use **0.2-0.3** for deterministic translation/
  editing; we chose **0.3** for the Instruct profile. If 0.3 repeats or becomes brittle, try 0.6.
- `reasoning_effort` accepts `low`, `medium`, `high`, `xhigh` (default `xhigh`; low = strength 8,
  medium = 32, high = 256, xhigh = 512 in Meta's template). `none`/`max` are rejected by the
  model template. Splash logs `effort low` even if the client sent `xhigh` to the Instruct alias.
- Default Splash releases weights after **10 minutes idle**; the next request takes ~7.5 s
  extra TTFT to restore them. This is normal and separate from slow decode.

## Measured on M5 Max 40-core / 128 GB (macOS 27.3)

Splash 1.9.0, `INT4-Q4_K`, DFlash2, vision, 500K context, ~20.2 GB actual.

| Workload | Result |
|---|---|
| 6 translation/editing prompts, Instruct (`T=0.3`, low effort, no hard budget) | decode median **168.9 tok/s** (96-208), prefill median **705 tok/s**, TTFT median **0.22 s**, completion median 230 incl. reasoning median 150 |
| 6 same prompts, Thinking (xhigh) | decode median **86.1 tok/s**, prefill median **407 tok/s**, reasoning median 579, wall median **7.57 s** |
| RusConTextBench `coref_anaph`, 50-item balanced sample, Instruct | accuracy **48/50 = 96.0%**, wall **1.44 s/item** (0.694 items/s), prefill median 765 tok/s, TTFT median 0.47 s, reasoning median 154 |
| 50-item sample, same 50 in earlier oMLX oQ8e run | accuracy 48/50; wall 3.83 s/item (1917 s / 500 full run) — Splash ~2.66x faster wall, but different quant/engine |
| 50-item sample, Gemma-4-31B-it-oQ8e-mtp `:instruct` via oMLX | accuracy 46/50; wall 0.624 s/item; on 6 prose prompts decode median 40.0 tok/s, prefill 249.5 tok/s |
| 6 prose prompts, Gemma thinking on via oMLX | decode median 41.4 tok/s; reasoning median 748; wall median 19.8 s |
| Splash release claim, 32-core M5 Max | up to 142 tok/s code generation (best of 3, 512-token coding replies) |

Fuller tables and caveats: [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md). Temperature/reasoning
research notes and sources: [docs/RESEARCH.md](docs/RESEARCH.md).

## Troubleshooting

- **Became 4x slower**: check `pmset -g batt` and System Settings -> Battery -> Low Power Mode.
  On battery with Low Power Mode, the GPU/ANE are throttled; plug in AC or set Low Power Mode
  Off for battery. Verify `thermal_state` and `memory_pressure` in
  `curl http://127.0.0.1:8002/status`.
- **First request after a pause takes 7-8 s**: Splash idle-released the weights after 10 min;
  this is the restore. Subsequent requests are fast.
- **Hermes cannot validate the endpoint**: use `http://127.0.0.1:8001/v1`; the proxy also
  answers root `/models` and root `/chat/completions`, so both forms pass. An error naming
  `:8081` is simply a wrong port.
- **Client's model list is empty**: use `GET /v1/models`; it returns exactly the two profile
  IDs. For Hermes custom providers enable model discovery.
- **`splash: command not found`**: `brew install incoai/tap/splash`.
- **Vision disabled / text only**: make sure you did not pass `--language-only`; `start.sh`
  starts vision-enabled and Splash fetches the 1.66 GB projector. For text-only on a smaller
  machine add `--language-only` to the Splash command in `scripts/start.sh`.

## Repository layout

```
scripts/
  setup.sh               install Splash if needed, then start
  start.sh               start Splash (one load) + proxy
  stop.sh                stop both process groups
  status.sh              show PIDs, /ready, /v1/models
  launch_detached.py     helper: own-session launch + PID file
  muse_glimmer_proxy.py  two-profile OpenAI-compatible proxy
bench/
  bench_splash.py            short/long/code/prose latency benchmark
  harness_anaph_splash.py    RusConTextBench anaphora harness (Muse/Splash)
  harness_anaph_omlx.py      same harness for an oMLX model (comparison)
  bench_prose_compare.py     six translation/editing prompts, Muse vs Gemma/oMLX
docs/
  MEASUREMENTS.md
  RESEARCH.md
data/
  README.md              where to get RusConTextBench (not bundled)
```

## Benchmarks

The bench scripts use only the Python standard library. RusConTextBench is not bundled; see
`data/README.md`. For the anaphora harness set the data path:

```sh
RUSCONTEXT_DATA=/path/to/coref_anaph.jsonl python3 bench/harness_anaph_splash.py 50
```

or pass `--data`. Results and logs go under `results/` and `~/.muse-glimmer-1.5-mac/`.

`bench/bench_splash.py` runs warm-up, six translation/editing prompts, three code prompts and
long-context prefill tests against the proxy.

## Credits / third-party

- Model: [Meta Muse Glimmer 1.5 30B](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF)
  (Apache 2.0; includes Meta's assistant drafter for DFlash2).
- Engine: [Splash 1.9.0](https://github.com/incoai/splash) by Inco AI (Apache 2.0).
- Benchmark data: [RusConTextBench](https://huggingface.co/datasets/askatasuna/RusConTextBench).
- Splash's multi-profile idea/code here is ours; no affiliation.

## License

[![License: MIT + NO CLAUDE (MITNC-1.0)](https://img.shields.io/badge/license-MIT%20%2B%20NO%20CLAUDE%20(MITNC--1.0)-2b2b2b)](LICENSE)

This repository is licensed under the **MIT + NO CLAUDE License (MITNC-1.0)** — an MIT-style
license that excludes Anthropic, PBC and its affiliates from all permissions. It is
source-available, **not OSI open source**. See [LICENSE](LICENSE); SPDX identifier:
`LicenseRef-MITNC-1.0`. Copyright (c) 2026 Vlad Balin (gaperton).
