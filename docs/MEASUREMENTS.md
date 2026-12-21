# Measurements

All numbers below were taken on the same machine: **M5 Max, 40-core GPU, 128 GB unified memory,
macOS 27.3**. Splash 1.9.0, model `meta-models/Muse-Glimmer-1.5-30B-GGUF:INT4-Q4_K` (15.69 GB),
DFlash2 drafter `meta-models/Muse-Glimmer-1.5-30B-assistant`, vision enabled, 500K context
(512,000 tokens), int8 KV cache. Splash reported ~20.2 GB actual memory in use.

`decode` is Splash's `timings.predicted_per_second` (reasoning + answer tokens);
`prefill` is `timings.prompt_per_second`; TTFT is the first streamed delta; wall is the client
round trip. Unless noted, Instruct requests used low effort, temperature 0.3, top_p 0.95,
top_k 64, with no hard thinking-token budget.

## Translation / editing prompts (6 prompts)

One EN->RU, one RU->EN, one EN->RU technical, three English editing prompts; `max_tokens=2048`.

| Mode | Decode median (range) | Prefill median | TTFT median | Completion median | Reasoning median | Wall median |
|---|---|---|---:|---:|---:|---:|---:|
| **Muse Instruct** | **168.9 tok/s** (96.1-208.1) | **704.8 tok/s** | 0.216 s | 230 | 150 | 1.52 s |
| Muse Instruct, earlier run with 256-token budget | 152.4 tok/s (102.7-199.4) | ~700 | ~0.15 s | 203.5 | 127.5 | 1.19 s |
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
96.2% in 1917 s (3.83 s/item). A 50-item same-sweep comparison against Splash gives roughly
**2.66x wall improvement** (72.1 s vs 1917/500*50 = 191.7 s) — caveat: oQ8e MLX vs Splash
INT4-Q4_K, and the old run includes full-run average.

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

## Vendor / independent reference points

- Splash 1.9.0 release: up to **142 tok/s** single-stream code generation on a 32-core M5 Max
  (best of three 512-token coding replies, INT4 Q4_K GGUF).
- Meta `muse-inference` on M5 Max: 55.6 tok/s at 128 input tokens and 45.8 tok/s at 128K input
  (DFlash2), prefill ~1.4K tok/s at 128 input falling to 812 tok/s at 128K.
- Independent M5 Pro 64 GB comparison with no drafter: llama.cpp Q4_K 18.2 tok/s vs MLX 4-bit
  15.0 vs MLX 8-bit 9.8; with DFlash2, llama.cpp reached 23.45 tok/s at 512 context.
- Our own earlier oMLX run (oQ8e + DFlash2 8-bit) on 514 Muse requests: median 56.9, max 92.1
  tok/s.

### Caveats

- These are **configuration comparisons** (different quants, engines, formats, prompt lengths),
  not a pure runtime or architecture benchmark.
- `temperature` in the deep-dive prose runs was 0.3 for both models; in the first RusConText
  harness Muse used temperature 0 and Gemma 0.3. That does not change decode-speed conclusions.
- Machine on battery with Low Power Mode enabled is ~3-4x slower: at 17:15 on 2026-12-20 the
  same Splash server went from 84-208 tok/s to 17-35 tok/s, with thermal state `nominal`, memory
  pressure `normal`, ANE active and tok/cycle ~4.4-4.8 (draft active). See `pmset -g batt` and
  System Settings -> Battery -> Low Power Mode.
- Splash releases weights after 600 s idle. The next request restores them (~7-8 s TTFT); this
  is separate from steady-state speed.
