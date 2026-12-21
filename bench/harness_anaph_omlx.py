#!/usr/bin/env python3
"""Run the same RusConTextBench anaphora sample through an oMLX model, recording latency/usage."""
import json
import os
import random
import re
import statistics
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("BENCH_BASE", "http://127.0.0.1:8000").rstrip("/")
KEY = os.environ.get("BENCH_KEY")
if not KEY:
    try:
        KEY = json.load(open(os.path.expanduser("~/.omlx/settings.json")))["auth"]["api_key"]
    except Exception:
        KEY = ""
HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "..", "results")
DATA = os.environ.get("RUSCONTEXT_DATA", os.path.join(HERE, "..", "data", "coref_anaph.jsonl"))
os.makedirs(RESULTS, exist_ok=True)

PROMPT = """Ты разрешаешь анафору в русском тексте.

Текст:
{text}

Анафора: «{span}»

Кандидаты:
{cands}

На какой кандидат указывает анафора «{span}»? Ответь только номером кандидата (1, 2, 3...). Если разрешить невозможно, ответь словом unspecified."""

def load_items(path):
    items = []
    for line in open(path):
        d = json.loads(line)
        items.append({
            "text": d["text"], "span": d["meta"]["anaphoric_span"],
            "choices": d["meta"]["choices"], "gold": int(d["answer"]),
            "file": d["meta"]["filename"],
        })
    return items

def sample_items(items, n, seed=42):
    items = list(items)
    random.Random(seed).shuffle(items)
    by = {}
    for it in items:
        by.setdefault(it["gold"], []).append(it)
    sample = []
    while len(sample) < n and any(by.values()):
        for a in list(by):
            if by[a] and len(sample) < n:
                sample.append(by[a].pop())
    return sample

def build_prompt(it):
    cands = "\n".join(f"{i+1}. {c}" for i, c in enumerate(it["choices"]))
    return PROMPT.format(text=it["text"], span=it["span"], cands=cands)

def parse(out, n_choices=5):
    t = out.strip().lower()
    truncated = t.startswith("trunc_tail:")
    if (not truncated) and "unspecified" in t:
        return "unspecified"
    hits = re.findall(r"(?<![\d.,])(\d)(?![\d])", t)
    for h in reversed(hits):
        k = int(h)
        if 1 <= k <= n_choices:
            return k
    return None

def ask(model, prompt, extra=None, temperature=0.3, max_tokens=3072):
    body = {
        "model": model,
        "temperature": temperature,
        "top_p": 0.95,
        "top_k": 64,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if extra:
        body.update(extra)
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"},
    )
    t0 = time.perf_counter()
    first = None
    usage = None
    finish = None
    content_parts = []
    reasoning_parts = []
    error = None
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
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
                    error = ev["error"]
                    break
                if ev.get("usage") is not None:
                    usage = ev["usage"]
                for ch in ev.get("choices") or []:
                    delta = ch.get("delta") or {}
                    text = delta.get("content") or ""
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if (text or reasoning) and first is None:
                        first = time.perf_counter() - t0
                    if text:
                        content_parts.append(text)
                    if reasoning:
                        reasoning_parts.append(reasoning)
                    if ch.get("finish_reason"):
                        finish = ch["finish_reason"]
    except urllib.error.HTTPError as e:
        error = {"http_error": e.code, "body": e.read().decode("utf-8", "replace")}
    except Exception as e:
        error = {"exception": repr(e)}
    wall = time.perf_counter() - t0
    content = "".join(content_parts).strip()
    reasoning = "".join(reasoning_parts)
    return {
        "content": content, "reasoning": reasoning, "usage": usage or {},
        "finish_reason": finish, "ttft_s": round(first, 3) if first is not None else None,
        "wall_s": round(wall, 3), "error": error,
    }

def main():
    if len(sys.argv) < 3:
        print("usage: harness_anaph_omlx.py MODEL N [--out PATH] [--data PATH]")
        sys.exit(2)
    model = sys.argv[1]
    n = int(sys.argv[2])
    out = os.path.join(RESULTS, "anaph-" + re.sub(r"[^A-Za-z0-9._-]+", "-", model) + ".jsonl")
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    data = DATA
    if "--data" in sys.argv:
        data = sys.argv[sys.argv.index("--data") + 1]
    sample = sample_items(load_items(data), n, 42)
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line)
            done.add((r["file"], r["span"]))
    todo = [it for it in sample if (it["file"], it["span"]) not in done]
    print(f"{model}: resume {len(done)} done, {len(todo)} to go -> {out}", flush=True)
    with open(out, "a") as f:
        for i, it in enumerate(todo):
            prompt = build_prompt(it)
            res = ask(model, prompt)
            pred = parse(res["content"] or res["reasoning"][-300:], len(it["choices"]))
            row = {
                "model": model,
                "file": it["file"], "span": it["span"], "gold": it["gold"],
                "pred": pred, "ok": pred == it["gold"], "raw": (res["content"] or "")[:300],
                "finish_reason": res["finish_reason"], "ttft_s": res["ttft_s"], "wall_s": res["wall_s"],
                "usage": res["usage"], "reasoning_chars": len(res["reasoning"]),
                "reasoning_preview": res["reasoning"][:200], "error": res["error"],
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            u = res["usage"]
            det = u.get("completion_tokens_details") or {}
            print(
                f"{i+1}/{len(todo)} {it['file']} gold={it['gold']} pred={pred} ok={row['ok']} "
                f"wall={row['wall_s']}s ttft={row['ttft_s']}s prompt={u.get('prompt_tokens')} "
                f"comp={u.get('completion_tokens')} reason={det.get('reasoning_tokens')} "
                f"gen_tps={u.get('generation_tokens_per_second')} pp_tps={u.get('prompt_tokens_per_second')}",
                flush=True,
            )
    rows = [json.loads(l) for l in open(out) if l.strip()]
    print(f"\nDONE n={len(rows)} acc={sum(r['ok'] for r in rows)/len(rows):.3f}")
    for field in ("wall_s", "ttft_s"):
        vals = [r[field] for r in rows if r.get(field) is not None]
        print(f"{field}: mean={statistics.mean(vals):.3f} median={statistics.median(vals):.3f}")
    for key in ("generation_tokens_per_second", "prompt_tokens_per_second", "reasoning_tokens", "completion_tokens", "prompt_tokens"):
        vals = []
        for r in rows:
            u = r.get("usage") or {}
            if key in ("reasoning_tokens", "completion_tokens", "prompt_tokens"):
                if key == "reasoning_tokens":
                    v = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
                else:
                    v = u.get(key)
            else:
                v = u.get(key)
            if isinstance(v, (int, float)):
                vals.append(v)
        if vals:
            vals.sort()
            print(f"{key}: n={len(vals)} mean={statistics.mean(vals):.2f} median={statistics.median(vals):.2f} min={vals[0]:.2f} max={vals[-1]:.2f}")

if __name__ == "__main__":
    main()
