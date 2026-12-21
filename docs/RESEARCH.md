# Temperature, reasoning effort and thinking budget notes

Checked 2026-12-20 against Meta's Muse Glimmer 1.5 docs
([prompting](https://dev.meta.ai/docs/muse-glimmer/prompting),
[settings](https://dev.meta.ai/docs/muse-glimmer/settings)), Splash 1.9.0 and community reports.

## There is no native "Instruct / thinking off" mode

Muse Glimmer 1.5 always reasons before the answer: the chat template opens a private reasoning
turn, then a user-facing turn. `enable_thinking: false` does not disable reasoning, and the
template accepts only four effort levels:

| effort | internal "Reasoning strength" |
|---|---:|
| `low` | 8 |
| `medium` | 32 |
| `high` | 256 |
| `xhigh` (default) | 512 |

`none`/`max` are rejected by the template (some engines alias them to `low`/`xhigh`; the model
still reasons). Our `muse-glimmer-instruct` profile is therefore **Instruct-like** — lowest
effort plus lower temperature, not zero thinking.

The template gives a system-prompt line `Reasoning strength: N.` precedence over
`reasoning_effort`; use a number from the table, not an effort word. Our proxy forces the
request fields but cannot stop a client that injects that system line.

## Temperature

- Meta's defaults: **temperature 1.0, top_p 0.95, top_k 64**; Meta warns that greedy /
  temperature 0 can loop or become repetitive.
- Community deterministic setups commonly use **0.2-0.3**; we chose **0.3** for
  `muse-glimmer-instruct`, keeping 0.95/64. If output looks brittle or repetitive, try 0.6.

## Hard limiting the thinking budget

Splash can hard-cap reasoning tokens: server-wide with
`splash serve --thinking-token-budget N`, per request with `thinking_token_budget: N`
(Anthropic Messages: `thinking.budget_tokens >= 1024`). When the budget is exhausted Splash
forces the model to answer — the model never stops thinking entirely.

We measured **no hard budget** on 50 RusConTextBench anaphora prompts (low effort): mean
**158.4** reasoning tokens, median **153.5**, p90 **214**, max **288**; only 2/50 exceeded 256.
A 256-token budget is therefore a loose safety rail for short tasks; 192 starts to bind on
~1 in 5. Note that reasoning tokens count inside `max_tokens` — leave generous headroom for
xhigh tasks.

## Cost in sleep

Per Meta's measurements, the default (xhigh) configuration uses a median **74.5K output tokens
per task**. That is why the low-effort profile helps so much for translation/editing and short
queries; keep xhigh for harder coding/agentic work.

## Splash runtime notes

- Splash **1.9.0+** is required; earlier versions do not know the Muse Glimmer family.
- `--idle-release` defaults to 600 s: weights are released when idle and the next request
  restores them (~7.5 s extra TTFT). Steady-state decoding is unaffected.
- On battery with macOS Low Power Mode, expect a 3-4x slowdown on M-series GPUs; plug in AC.
