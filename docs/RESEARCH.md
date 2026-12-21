# Temperature, reasoning effort and thinking budget notes

Checked 2026-12-20 against Meta's Muse Glimmer 1.5 docs, Splash 1.9.0 and community reports.

## There is no native "Instruct / thinking off" mode

Muse Glimmer 1.5 always reasons before the answer. Its chat template opens a private reasoning
turn (`assistant to=self`) and then a user-facing turn (`assistant to=user`). Consequently
`enable_thinking: false` does not disable reasoning, and requests must use a real effort level.

`reasoning_effort` accepted by the template:

| effort | internal "Reasoning strength" |
|---|---:|
| `low` | 8 |
| `medium` | 32 |
| `high` | 256 |
| `xhigh` (default) | 512 |

Values outside these four (e.g. `none`, `max`) are rejected by the Meta template. Some engines
alias `none`/`minimal` to `low` or `max` to `xhigh` — Splash documents that mapping; the model
still reasons.

Sources:
- <https://dev.meta.ai/docs/muse-glimmer/prompting>
- <https://dev.meta.ai/docs/muse-glimmer/settings>

So our `muse-glimmer-instruct` profile is an **Instruct-like** profile: lowest effort (`low`) +
lower temperature, not zero thinking. `muse-glimmer-thinking` keeps the template default
(`xhigh`) and default sampling.

## Temperature

- Meta's published sampling defaults for Muse Glimmer 1.5: **temperature 1.0, top_p 0.95,
  top_k 64**. Meta warns that greedy / temperature 0 can loop or become repetitive.
- Splash accepts temperatures in 0-2; a nonzero value below 0.01 is clamped to 0.01, so 0 is
  the only true greedy setting.
- Community usage for deterministic tasks is commonly **0.2-0.3**, often with the same
  `top_p 0.95`, `top_k 64`:
  - [Shiftedx MLX model card](https://huggingface.co/Shiftedx/Muse-Glimmer-1.5-30B-QAD-INT4-Vision-MLX)
    lists tuned settings using 0.2 as well as Meta's 1.0 defaults.
  - [tonyd2wild prompting guide](https://github.com/tonyd2wild/Muse-Glimmer-1.5-30B-2x-RTX3090/blob/main/PROMPTING.md)
    reports temperature 0 is fine for extraction/tool routing in its tests, but is not
    deterministic under concurrent batching.
- We chose **0.3** for `muse-glimmer-instruct`, keeping 0.95/64. If output looks brittle or
  repetitive, test 0.6; if you need exact reproducibility, temperature 0 works at the cost of
  the loop risk Meta warns about.
- The model's template gives a system-prompt line `Reasoning strength: N.` precedence over
  `reasoning_effort`. Use a number from the table (e.g. `Reasoning strength: 8.`), not an effort
  word. Our proxy forces the request fields but cannot stop a client that injects that system
  line.

## Hard limiting the thinking budget

Splash can hard-cap reasoning tokens with:

- server default: `splash serve --thinking-token-budget N`
- per request: `thinking_token_budget: N` (Chat Completions and Responses; Anthropic Messages
  accepts `thinking.budget_tokens >= 1024` for enabled thinking).

For Muse Glimmer, Splash's output parser knows the channel protocol; when the budget is
exhausted it forces `<|eom|>` and opens the visible-answer channel
(`<|start|>assistant to=user<|message|>`). The model never stops thinking entirely; the budget
just forces it to answer.

We measured **no hard budget** on 50 RusConTextBench anaphora prompts (low effort):
mean **158.4** reasoning tokens, median **153.5**, p90 **214**, max **288**. Only 2/50 exceeded
256 and 11/50 exceeded 192. A 256-token budget is therefore a loose safety rail for short
tasks; 192 starts to bind on ~1 in 5. For longer reasoning tasks raise the budget or omit it.

Community notes and gotchas:
- Reddit reports overthinking/tool loops and recommends lower effort/budget and shorter tool
  descriptions: <https://www.reddit.com/r/LocalLLaMA/comments/1vlhdu7/muse_glimmer_overthinking_like_crazy/>
- A 3090 benchmark notes that reasoning counts inside `max_tokens`; xhigh can consume hundreds
  of tokens before the visible answer (use >=16k headroom for long tasks):
  <https://www.reddit.com/r/LocalLLM/comments/1vkr0vr/muse_glimmer_on_one_3090_a_max_tokens_gotcha_that/>
- An engine bug report confirms `reasoning_effort: none`, `enable_thinking: false` and a zero
  thinking budget do not turn Muse Glimmer reasoning off:
  <https://github.com/jesdga95/basalt/issues/3466>
- Independent head-to-heads find `low` often enough: e.g. the Shiftedx card reports similar
  quality to xhigh at ~4.7x fewer output tokens; a 12/12 extraction/tool-routing test reported
  median 113 reasoning tokens at low vs 752 unset
  (<https://github.com/tonyd2wild/Muse-Glimmer-1.5-30B-2x-RTX3090/blob/main/PROMPTING.md>).

## Cost in sleep

Per Meta's measurements, Muse Glimmer 1.5 uses a median **74.5K output tokens per task** under
its normal (xhigh) configuration. This is why the low-effort profile helps so much for
translation/editing and short queries; keep xhigh for harder coding/agentic work.

## Splash runtime notes

- Splash 1.9.0 is required for Muse Glimmer 1.5; earlier versions do not know the family.
- The official Splash benchmark for Muse Glimmer 1.5 is **up to 142 tok/s** code generation on
  a 32-core M5 Max (best of three 512-token coding replies, INT4 Q4_K GGUF, DFlash2).
- On our 40-core M5 Max with this recipe: 169 tok/s median decode for translation/editing
  (Instruct), 86 tok/s in xhigh Thinking mode.
- Splash does not support arbitrary MLX models; it supports a fixed roster of families
  (Muse Glimmer 1.5 is one) and can read several formats for them (GGUF, MLX, BF16, NVFP4, ...).
- `--idle-release` defaults to 600 s of no requests: weights are released and the next request
  restores them in ~7.5 s (extra TTFT). Not a slowdown of steady-state decoding.
- On battery with macOS Low Power Mode enabled, expect a 3-4x slowdown on M-series GPUs; plug
  in AC or turn Low Power Mode off for the battery profile.
