#!/usr/bin/env python3
"""Benchmark Muse-Glimmer 1.5 on Splash (OpenAI-compatible streaming API)."""
import json
import os
import statistics
import sys
import time
import urllib.request
import urllib.error

BASE = os.environ.get("MUSE_PROXY_URL", "http://127.0.0.1:8001").rstrip("/")
URL = BASE + "/v1/chat/completions"
MODEL = os.environ.get("MUSE_MODEL", "muse-glimmer-instruct")
OUT = os.environ.get("MUSE_BENCH_OUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "bench-splash.jsonl"))
os.makedirs(os.path.dirname(OUT), exist_ok=True)

def stream_request(label, messages, *, reasoning_effort="low", thinking_token_budget=256,
                   max_tokens=2048, temperature=0.3, top_p=0.95, top_k=64):
    body = {
        "model": MODEL,
        "messages": messages,
        "reasoning_effort": reasoning_effort,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": top_p,
        "top_k": top_k,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if thinking_token_budget is not None:
        body["thinking_token_budget"] = thinking_token_budget
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    usage = None
    timings = None
    first_delta_s = None
    first_content_s = None
    content_parts = []
    reasoning_parts = []
    finish_reason = None
    error_body = None
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    ev = json.loads(payload)
                except Exception:
                    continue
                if ev.get("error"):
                    error_body = ev
                    break
                if ev.get("usage") is not None:
                    usage = ev["usage"]
                if ev.get("timings") is not None:
                    timings = ev["timings"]
                for ch in ev.get("choices") or []:
                    delta = ch.get("delta") or {}
                    text = delta.get("content") or ""
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if text or reasoning:
                        now = time.perf_counter()
                        if first_delta_s is None:
                            first_delta_s = now - t0
                        if text and first_content_s is None:
                            first_content_s = now - t0
                    if text:
                        content_parts.append(text)
                    if reasoning:
                        reasoning_parts.append(reasoning)
                    if ch.get("finish_reason"):
                        finish_reason = ch["finish_reason"]
                    if ch.get("timings"):
                        timings = ch["timings"]
    except urllib.error.HTTPError as e:
        error_body = {"http_error": e.code, "body": e.read().decode("utf-8", "replace")}
    except Exception as e:
        error_body = {"exception": repr(e)}
    wall_s = time.perf_counter() - t0
    rec = {
        "label": label,
        "settings": {
            "reasoning_effort": reasoning_effort,
            "thinking_token_budget": thinking_token_budget,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
        },
        "wall_s": round(wall_s, 3),
        "ttft_s": round(first_delta_s, 3) if first_delta_s is not None else None,
        "first_content_s": round(first_content_s, 3) if first_content_s is not None else None,
        "usage": usage,
        "timings": timings,
        "finish_reason": finish_reason,
        "content_chars": len("".join(content_parts)),
        "reasoning_chars": len("".join(reasoning_parts)),
        "content_preview": "".join(content_parts)[:240],
        "reasoning_preview": "".join(reasoning_parts)[:240],
        "error": error_body,
    }
    with open(OUT, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec

def show(rec):
    t = rec.get("timings") or {}
    u = rec.get("usage") or {}
    print(json.dumps({
        "label": rec["label"],
        "wall_s": rec["wall_s"],
        "ttft_s": rec["ttft_s"],
        "prompt_n": t.get("prompt_n"),
        "prompt_tps": round(t.get("prompt_per_second", 0), 1) if t.get("prompt_per_second") else None,
        "predicted_n": t.get("predicted_n"),
        "decode_tps": round(t.get("predicted_per_second", 0), 1) if t.get("predicted_per_second") else None,
        "cache_n": t.get("cache_n"),
        "draft_n": t.get("draft_n"),
        "draft_accepted": t.get("draft_n_accepted"),
        "completion_tokens": u.get("completion_tokens"),
        "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        "finish": rec["finish_reason"],
        "content_chars": rec["content_chars"],
        "reasoning_chars": rec["reasoning_chars"],
        "error": rec["error"],
    }, ensure_ascii=False))

TRANS = [
    ("translate_en_ru_1",
     "Translate the following English text into Russian. Preserve the business tone and terminology. Return only the translation.\n\n"
     "The quarterly review showed that subscription renewals remained stable, but enterprise churn increased in two regional markets. "
     "The board asked management to prioritize retention among mid-sized accounts while keeping support costs under control. "
     "A new pricing proposal will be tested next month, and the results will be presented at the next planning meeting. "
     "No final decision has been made about the proposed restructuring of the sales team."),
    ("translate_ru_en_1",
     "Translate the following Russian text into English. Preserve the formal tone. Return only the translation.\n\n"
     "Совет директоров одобрил бюджет на следующий квартал, но потребовал уточнить расходы на облачную инфраструктуру. "
     "Финансовый департамент подготовит обновлённую оценку до конца недели. "
     "Если прогноз по выручке не изменится, компания сохранит текущий план найма. "
     "Отдельное внимание будет уделено срокам интеграции новой системы отчётности."),
    ("translate_en_ru_2",
     "Translate the following English technical note into Russian. Keep the meaning exact and use natural Russian technical style. Return only the translation.\n\n"
     "The service caches completed requests in fixed-size blocks. When a new request shares a prefix with an earlier request, the runtime reuses the cached blocks instead of recomputing them. "
     "Cache entries are invalidated when the underlying model changes. Operators should monitor memory pressure and ensure that the cache budget leaves enough room for active sequences. "
     "If memory is exhausted, the scheduler queues new requests until capacity becomes available."),
]
EDIT = [
    ("edit_1",
     "Edit the following paragraph for grammar, punctuation, and clarity. Keep the meaning and tone. Return only the edited text.\n\n"
     "The team have completed there review of the incident, and they is now preparing a short summary for the customer. "
     "The outage begin at 09:12 when a database migration overlap with peak traffic. "
     "Engineers roll back the change and service restored at 09:31. "
     "No orders was lost, but some customers experienced timeouts during the affected period."),
    ("edit_2",
     "Edit the following paragraph for grammar and style. Keep the meaning and tone. Return only the edited text.\n\n"
     "Our new release include three major improvments: faster startup, a simpler configuration format, and better error messages. "
     "The update also fix several bugs that was reported by users over the last month. "
     "We recommend that all customers upgrade before the end of the quarter, because older versions will not receive security updates after that date."),
    ("edit_3",
     "Edit the following paragraph for grammar, punctuation, and clarity. Keep the meaning and tone. Return only the edited text.\n\n"
     "During the meeting, the supplier explained that the delay was caused by a shortage of components, but they expect the situation to improve next month. "
     "The customer asked whether the contract penalties will apply, and the legal team said they are reviewing the exact terms. "
     "A follow-up call is scheduled for Friday to confirm the revised delivery dates."),
]

CODE = ("code_bst",
        "Write a Python implementation of a binary search tree with insert, search, and delete operations, plus pytest tests. Return only code.")

def long_prompt(chars, nonce):
    base = (
        "Internal operations note. The warehouse team reviewed the weekly schedule and confirmed that the morning shift starts at seven. "
        "The maintenance crew inspected the conveyor, replaced two worn belts, and recorded the serial numbers in the log. "
        "A delivery of packaging materials arrived at noon and was checked against the purchase order before unloading. "
        "The supervisor noted that the storage area should remain clear for the next shipment and that safety signs must be visible. "
        "No injuries were reported, and the fire exits were verified as unobstructed. "
    )
    text = []
    i = 0
    while sum(len(x) for x in text) < chars:
        text.append(f"Entry {i}: {base}")
        i += 1
    return (
        f"Read the following internal note. After reading it, reply with exactly one word: BLUE.\n"
        f"Reference marker: {nonce}.\n\n" + "".join(text) + "\n\nReply with exactly: BLUE"
    )

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "warmup"):
        rec = stream_request("warmup", [{"role": "user", "content": "Reply with OK."}],
                             reasoning_effort="low", thinking_token_budget=256,
                             max_tokens=128, temperature=0.3)
        show(rec)
    if mode in ("all", "prose"):
        for name, text in TRANS + EDIT:
            rec = stream_request(name, [{"role": "user", "content": text}],
                                 reasoning_effort="low", thinking_token_budget=256,
                                 max_tokens=2048, temperature=0.3)
            show(rec)
    if mode in ("all", "code"):
        name, text = CODE
        for i in range(1, 4):
            rec = stream_request(f"{name}_{i}", [{"role": "user", "content": text}],
                                 reasoning_effort="low", thinking_token_budget=256,
                                 max_tokens=2048, temperature=0.3)
            show(rec)
    if mode in ("all", "long"):
        p16 = long_prompt(60000, "muse-bench-16k-A")
        rec = stream_request("long_16k_cold", [{"role": "user", "content": p16}],
                             reasoning_effort="low", thinking_token_budget=16,
                             max_tokens=32, temperature=0.0, top_p=0.95, top_k=64)
        show(rec)
        rec = stream_request("long_16k_cached", [{"role": "user", "content": p16}],
                             reasoning_effort="low", thinking_token_budget=16,
                             max_tokens=32, temperature=0.0, top_p=0.95, top_k=64)
        show(rec)
        p32 = long_prompt(120000, "muse-bench-32k-B")
        rec = stream_request("long_32k_cold", [{"role": "user", "content": p32}],
                             reasoning_effort="low", thinking_token_budget=16,
                             max_tokens=32, temperature=0.0, top_p=0.95, top_k=64)
        show(rec)

if __name__ == "__main__":
    main()
