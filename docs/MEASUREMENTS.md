# Measurements

This is the measured performance of the Splash recipe in this repository: what Muse Glimmer
1.5 30B actually delivers on one Apple Silicon machine, with side-by-side numbers for
Gemma 4 31B via oMLX. Purpose: set realistic expectations for this setup and pin every number
to one reproducible configuration.

## Test setup

All numbers were taken on one machine: **M5 Max, 40-core GPU, 128 GB unified memory, macOS
27.3**. Splash 1.9.0, model `meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K` (15.69 GB),
DFlash2 drafter `meta-models/Muse-Glimmer-1.5-30B-assistant`, vision enabled, 500K context
(512,000 tokens), int8 KV cache. Splash reported ~20.2 GB actual memory in use.

`decode` is Splash's `timings.predicted_per_second` (reasoning + answer tokens); `prefill` is
`timings.prompt_per_second`; TTFT is the first streamed delta; wall is the client round trip.
Unless noted, Instruct requests used low effort, temperature 0.3, top_p 0.95, top_k 64, with
no hard thinking-token budget.

## Translation / editing prompts (6 prompts)

One EN->RU, one RU->EN, one EN->RU technical, three English editing prompts; `max_tokens=2048`.

| Mode | Decode median (range) | Prefill median | TTFT median | Completion median | Reasoning median | Wall median |
|---|---:|---:|---:|---:|---:|---:|
| **Muse Instruct** | **168.9 tok/s** (96.1-208.1) | **704.8 tok/s** | 0.216 s | 230 | 150 | 1.52 s |
| **Gemma 4 31B `:instruct` via oMLX** | 40.0 tok/s (31.4-54.8) | 249.5 tok/s | 0.422 s | 69 | 0 | 2.15 s |

Instruct-to-Instruct: Muse is **4.2x raw decode**, **2.8x prefill**, but only **1.4x wall** on
these prose prompts because it emits roughly 3.3x as many completion tokens (reasoning + answer).
Muse's completion is not just answer text; the low-effort profile still thinks ~150 tokens.

## Thinking mode (same 6 prompts, `max_tokens=4096`)

| Mode | Decode median | Prefill median | Reasoning median | Wall mean | Wall median |
|---|---:|---:|---:|---:|---:|
| **Muse Thinking (xhigh)** | **86.1 tok/s** | 407 tok/s | 579 tokens | 9.24 s | 7.57 s |
| Gemma 4 31B thinking-on via oMLX | 41.4 tok/s | 234 tok/s | 748 tokens | 19.72 s | 19.81 s |

Muse Thinking was ~2.1x faster decode and ~2.1x faster wall-clock (mean) than Gemma's
thinking-on mode. Note: the Muse model cannot turn thinking off; xhigh is the default.

## RusConTextBench `coref_anaph`, 50-item balanced sample (seed 42)

Same Russian anaphora prompts, 50 items, sequential requests, `max_tokens=3072`,
temperature 0.3 / top_p 0.95 / top_k 64.

| Model / mode | Accuracy | Wall total | Wall mean | Wall median | Prefill median | TTFT median | Reasoning median |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Muse Glimmer 1.5 Instruct (Splash, low, no budget)** | 48/50 = 96.0% | 72.1 s | 1.441 s | 1.319 s | 765 tok/s | 0.474 s | 153.5 |
| Gemma 4 31B `:instruct` (oMLX, thinking off) | 46/50 = 92.0% | 31.2 s | 0.624 s | 0.607 s | 446 tok/s | 0.506 s | 0 |

For one-token Anaphora answers, Gemma is ~2.3x faster end-to-end because Muse spends ~154
reasoning tokens per item; Muse's prefill is still ~1.7x faster and its accuracy on this subset
was higher. Earlier oMLX `Muse-Glimmer-1.5-30B-oQ8e` on the full 500 items scored 481/500 =
96.2% in 1917 s (3.83 s/item) — a 50-item comparison against Splash gives roughly **2.66x wall
improvement** (72.1 s vs 191.7 s); caveat: oQ8e MLX vs Splash INT4-Q4_K.

### Thinking-token distribution (50 items, no token budget)

- mean **158.4**, median **153.5**, p90 **214**, min 65, max 288.
- completion mean 169.4; thinking is ~93.5% of output tokens.
- counts above thresholds: >96: 48/50, >128: 35/50, >192: 11/50, >256: 2/50.
- a hard budget of 256 would therefore have clipped only 2 of 50 items.

## Long context / prefill

On the earlier same-memory Splash instance (low effort, no budget, max_tokens small):

| Prompt tokens | Cold TTFT | Prefill | Cached repeat TTFT |
|---:|---:|---:|---:|
| 11,208 | 11.69 s | 958 tok/s | 0.132 s |
| 22,126 | 23.77 s | 933 tok/s | n/a |

## Caveats

- These are **configuration comparisons** (different quants, engines, formats, prompt lengths),
  not a pure runtime or architecture benchmark.
- Temperature was 0.3 for both models in the prose runs; the first RusConText harness used
  temperature 0 for Muse and 0.3 for Gemma. That does not change decode-speed conclusions.
- On battery with macOS Low Power Mode the machine is ~3-4x slower (84-208 -> 17-35 tok/s on
  the same server); plug in AC before benchmarking.
- Splash releases weights after 600 s idle; the next request pays ~7-8 s extra TTFT. This is
  separate from steady-state speed.
