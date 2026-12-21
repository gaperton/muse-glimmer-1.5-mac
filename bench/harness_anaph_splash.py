#!/usr/bin/env python3
"""RusConTextBench anaphora subset through Splash, with per-item usage/latency."""
import json
import os
import random
import re
import statistics
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("BENCH_BASE", "http://127.0.0.1:8001").rstrip("/")
MODEL = os.environ.get("MUSE_MODEL", "muse-glimmer-instruct")
HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "..", "results")
DEFAULT_DATA = os.environ.get("RUSCONTEXT_DATA", os.path.join(HERE, "..", "data", "coref_anaph.jsonl"))
OUT = os.environ.get("BENCH_OUT", os.path.join(RESULTS, "anaph-muse-glimmer-instruct.jsonl"))
MODEL_LABEL = os.environ.get("MUSE_LABEL", "Muse-Glimmer-1.5-30B-Splash-INT4-low-nobudget")
os.makedirs(RESULTS, exist_ok=True)
os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)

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
            "text": d["text"],
            "span": d["meta"]["anaphoric_span"],
            "choices": d["meta"]["choices"],
            "gold": int(d["answer"]),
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

def ask(prompt):
    body = {
        "model": MODEL,
        "temperature": 0,
        "max_tokens": 3072,
        "reasoning_effort": "low",
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    first = None
    usage = None
    timings = None
    finish = None
    content_parts = []
    reasoning_parts = []
    error = None
    with urllib.request.urlopen(req, timeout=300) as resp:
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
            if ev.get("timings") is not None:
                timings = ev["timings"]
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
    wall = time.perf_counter() - t0
    content = "".join(content_parts).strip()
    reasoning = "".join(reasoning_parts)
    raw_out = content if content else ("TRUNC_TAIL:" + reasoning[-300:] if reasoning else "")
    return {
        "raw_out": raw_out,
        "content": content,
        "reasoning": reasoning,
        "usage": usage,
        "timings": timings,
        "finish_reason": finish,
        "ttft_s": round(first, 3) if first is not None else None,
        "wall_s": round(wall, 3),
        "error": error,
    }

def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    data = DEFAULT_DATA
    if "--data" in sys.argv:
        data = sys.argv[sys.argv.index("--data") + 1]
    seed = 42
    if "--seed" in sys.argv:
        seed = int(sys.argv[sys.argv.index("--seed") + 1])
    items = load_items(data)
    sample = sample_items(items, n, seed)
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            r = json.loads(line)
            done.add((r["file"], r["span"]))
    todo = [it for it in sample if (it["file"], it["span"]) not in done]
    print(f"resume: {len(done)} done, {len(todo)} to go, target n={n}", flush=True)
    t_run = time.time()
    with open(OUT, "a") as f:
        for idx, it in enumerate(todo):
            prompt = build_prompt(it)
            res = ask(prompt)
            pred = parse(res["raw_out"], len(it["choices"]))
            row = {
                "model": MODEL_LABEL,
                "file": it["file"],
                "span": it["span"],
                "gold": it["gold"],
                "pred": pred,
                "ok": pred == it["gold"],
                "raw": res["content"][:300],
                "finish_reason": res["finish_reason"],
                "ttft_s": res["ttft_s"],
                "wall_s": res["wall_s"],
                "usage": res["usage"],
                "timings": res["timings"],
                "reasoning_chars": len(res["reasoning"]),
                "reasoning_preview": res["reasoning"][:200],
                "error": res["error"],
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            u = res["usage"] or {}
            det = u.get("completion_tokens_details") or {}
            t = res["timings"] or {}
            print(
                f"{idx+1}/{len(todo)} {it['file']} «{it['span']}» gold={it['gold']} pred={pred} "
                f"ok={row['ok']} wall={row['wall_s']}s ttft={row['ttft_s']}s "
                f"prompt={u.get('prompt_tokens')} comp={u.get('completion_tokens')} "
                f"reason={det.get('reasoning_tokens')} decode={t.get('predicted_per_second', 0):.1f}",
                flush=True,
            )
    rows = [json.loads(l) for l in open(OUT) if l.strip()]
    print(f"\nDONE n={len(rows)} elapsed_this_run={time.time()-t_run:.1f}s")
    if rows:
        ok = sum(r["ok"] for r in rows)
        print(f"acc={ok/len(rows):.3f} ({ok}/{len(rows)})")
        for key in ("wall_s", "ttft_s"):
            vals = [r[key] for r in rows if r.get(key) is not None]
            print(f"{key}: median={statistics.median(vals):.3f} mean={statistics.mean(vals):.3f}")
        for field, label in [
            (("usage", "completion_tokens_details", "reasoning_tokens"), "reasoning_tokens"),
            (("usage", "completion_tokens"), "completion_tokens"),
            (("usage", "prompt_tokens"), "prompt_tokens"),
            (("timings", "predicted_per_second"), "decode_tps"),
            (("timings", "prompt_per_second"), "prompt_tps"),
        ]:
            vals = []
            for r in rows:
                v = r
                for k in field:
                    v = v.get(k) if isinstance(v, dict) else None
                if isinstance(v, (int, float)):
                    vals.append(v)
            if vals:
                vals.sort()
                p90 = vals[min(len(vals) - 1, int(0.9 * len(vals)))]
                print(f"{label}: n={len(vals)} mean={statistics.mean(vals):.2f} median={statistics.median(vals):.2f} min={vals[0]:.2f} max={vals[-1]:.2f} p90={p90:.2f}")

if __name__ == "__main__":
    main()
