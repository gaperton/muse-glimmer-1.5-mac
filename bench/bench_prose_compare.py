#!/usr/bin/env python3
"""Run the six prose translation/editing prompts against Muse-Instruct (Splash) and Gemma-Instruct (oMLX)."""
import json
import os
import statistics
import sys
import time
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from bench_splash import TRANS, EDIT

OMLX_BASE = os.environ.get("OMLX_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
OMLX_KEY = os.environ.get("OMLX_KEY")
if not OMLX_KEY:
    try:
        OMLX_KEY = json.load(open(os.path.expanduser("~/.omlx/settings.json")))["auth"]["api_key"]
    except Exception:
        OMLX_KEY = ""
OUT = os.environ.get("PROSE_OUT", os.path.join(HERE, "..", "results", "prose-compare-results.jsonl"))
os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)

MUSE_BASE = os.environ.get("MUSE_PROXY_URL", "http://127.0.0.1:8001").rstrip("/")
TARGETS = [
    ("muse-instruct", MUSE_BASE + "/v1/chat/completions", os.environ.get("MUSE_MODEL", "muse-glimmer-instruct"), None),
    ("gemma-instruct", OMLX_BASE + "/v1/chat/completions", os.environ.get("OMLX_MODEL", "gemma-4-31B-it-oQ8e-mtp:instruct"), OMLX_KEY),
]

def call(url, model, key, prompt, max_tokens=2048):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "top_p": 0.95,
        "top_k": 64,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers)
    t0 = time.perf_counter()
    first = None
    usage = None
    timings = None
    finish = None
    content, reasoning = [], []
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
                if ev.get("timings") is not None:
                    timings = ev["timings"]
                for ch in ev.get("choices") or []:
                    d = ch.get("delta") or {}
                    text = d.get("content") or ""
                    rc = d.get("reasoning_content") or d.get("reasoning") or ""
                    if (text or rc) and first is None:
                        first = time.perf_counter() - t0
                    if text:
                        content.append(text)
                    if rc:
                        reasoning.append(rc)
                    if ch.get("finish_reason"):
                        finish = ch["finish_reason"]
    except urllib.error.HTTPError as e:
        error = {"http_error": e.code, "body": e.read().decode("utf-8", "replace")[:500]}
    except Exception as e:
        error = {"exception": repr(e)}
    wall = time.perf_counter() - t0
    return {
        "wall_s": round(wall, 3),
        "ttft_client_s": round(first, 3) if first is not None else None,
        "usage": usage or {},
        "timings": timings,
        "finish_reason": finish,
        "content_chars": len("".join(content)),
        "reasoning_chars": len("".join(reasoning)),
        "content_preview": "".join(content)[:120],
        "error": error,
    }

def main():
    with open(OUT, "w"):
        pass
    for name, url, model, key in TARGETS:
        for label, prompt in TRANS + EDIT:
            res = call(url, model, key, prompt)
            row = {"target": name, "label": label, "model": model, **res}
            with open(OUT, "a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            u = res["usage"]
            det = u.get("completion_tokens_details") or {}
            t = res.get("timings") or {}
            if name == "muse-instruct":
                dec = t.get("predicted_per_second")
                pp = t.get("prompt_per_second")
            else:
                dec = u.get("generation_tokens_per_second")
                pp = u.get("prompt_tokens_per_second")
            print(f"{name:15s} {label:18s} wall={res['wall_s']:6.3f} ttft={res['ttft_client_s']} "
                  f"comp={u.get('completion_tokens')} reason={det.get('reasoning_tokens')} "
                  f"decode={dec and round(dec,1)} pp={pp and round(pp,1)} err={res['error']}", flush=True)
    # summaries
    rows = [json.loads(l) for l in open(OUT) if l.strip()]
    for name in ("muse-instruct", "gemma-instruct"):
        rs = [r for r in rows if r["target"] == name and not r["error"]]
        walls = [r["wall_s"] for r in rs]
        ttft = [r["ttft_client_s"] for r in rs if r["ttft_client_s"] is not None]
        decs, pps, comps, reas = [], [], [], []
        for r in rs:
            u = r["usage"]
            det = u.get("completion_tokens_details") or {}
            comps.append(u.get("completion_tokens") or 0)
            reas.append(det.get("reasoning_tokens") or 0)
            if name == "muse-instruct":
                t = r.get("timings") or {}
                if t.get("predicted_per_second"):
                    decs.append(t["predicted_per_second"])
                if t.get("prompt_per_second"):
                    pps.append(t["prompt_per_second"])
            else:
                if u.get("generation_tokens_per_second"):
                    decs.append(u["generation_tokens_per_second"])
                if u.get("prompt_tokens_per_second"):
                    pps.append(u["prompt_tokens_per_second"])
        print(f"\n{name}: n={len(rs)} wall mean={statistics.mean(walls):.3f}s median={statistics.median(walls):.3f}s; "
              f"ttft median={statistics.median(ttft):.3f}s; decode median={statistics.median(decs):.1f} tok/s "
              f"(min {min(decs):.1f}, max {max(decs):.1f}); pp median={statistics.median(pps):.1f}; "
              f"completion median={statistics.median(comps):.0f}; reasoning median={statistics.median(reas):.0f}")

if __name__ == "__main__":
    main()
