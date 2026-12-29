#!/usr/bin/env python3
"""Expose one Splash Muse-Glimmer process as two virtual models (profiles).

muse-glimmer-instruct : temperature kept if sent, else 0.3; top_p 0.95; top_k 64.
                        Reasoning is suppressed by default: reasoning_effort low
                        (or an explicit positive effort when the client asks) and, for
                        tool-free requests, thinking_token_budget=0. It is enabled only
                        by an explicit positive reasoning_effort, enable_thinking=true,
                        or thinking.type=enabled; explicit none/off/false/disabled always
                        suppresses. Tool-bearing requests keep the budget unset, because
                        a zero budget suppresses tool calls. (Muse Glimmer cannot turn
                        thinking off; this is Splash's engine-level zero budget.)
muse-glimmer-thinking : untouched request (Splash/Meta defaults: T=1.0, top_p=.95, top_k=64, effort=xhigh)

Every value is configurable from .env: MUSE_MODEL_INSTRUCT, MUSE_MODEL_THINKING,
MUSE_INSTRUCT_TEMPERATURE, MUSE_INSTRUCT_TOP_P, MUSE_INSTRUCT_TOP_K,
MUSE_INSTRUCT_REASONING_EFFORT and MUSE_INSTRUCT_THINKING_BUDGET.

Only the request body is rewritten; one Splash process holds the weights.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
import sys
import time
from urllib.parse import urlsplit

LISTEN_HOST = os.environ.get("MUSE_PROXY_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("MUSE_PROXY_PORT", "8001"))
UPSTREAM_HOST = os.environ.get("MUSE_UPSTREAM_HOST", "127.0.0.1")
UPSTREAM_PORT = int(os.environ.get("MUSE_UPSTREAM_PORT", "8002"))
UPSTREAM_MODEL = os.environ.get("MUSE_UPSTREAM_MODEL", "muse-glimmer")
CONTEXT = int(os.environ.get("MUSE_CONTEXT", "512000"))
INSTRUCT_TEMP = float(os.environ.get("MUSE_INSTRUCT_TEMPERATURE", "0.3"))
INSTRUCT_TOP_P = float(os.environ.get("MUSE_INSTRUCT_TOP_P", "0.95"))
INSTRUCT_TOP_K = int(os.environ.get("MUSE_INSTRUCT_TOP_K", "64"))
INSTRUCT_THINKING_BUDGET = int(os.environ.get("MUSE_INSTRUCT_THINKING_BUDGET", "0"))
INSTRUCT_DEFAULT_EFFORT = os.environ.get("MUSE_INSTRUCT_REASONING_EFFORT", "low").strip().lower()
VALID_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")
if INSTRUCT_DEFAULT_EFFORT not in VALID_EFFORTS:
    raise SystemExit(
        "MUSE_INSTRUCT_REASONING_EFFORT must be one of: " + ", ".join(VALID_EFFORTS)
    )

INSTRUCT = (os.environ.get("MUSE_MODEL_INSTRUCT") or "muse-glimmer-instruct").strip()
THINKING = (os.environ.get("MUSE_MODEL_THINKING") or "muse-glimmer-thinking").strip()
MODEL_IDS = (INSTRUCT, THINKING)

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length",
}

def model_card(model_id, now):
    is_instruct = model_id == INSTRUCT
    return {
        "id": model_id,
        "object": "model",
        "created": now,
        "owned_by": "splash-profile",
        "max_model_len": CONTEXT,
        "context_length": CONTEXT,
        "vision": True,
        "input_modalities": ["text", "image", "video"],
        "reasoning": {
            "thinks": True,
            "efforts": list(VALID_EFFORTS) if is_instruct else ["low", "medium", "high", "xhigh"],
            "default": INSTRUCT_DEFAULT_EFFORT if is_instruct else "xhigh",
        },
        "sampling": (
            {"temperature": INSTRUCT_TEMP, "top_p": INSTRUCT_TOP_P, "top_k": INSTRUCT_TOP_K}
            if is_instruct
            else {"temperature": 1.0, "top_p": 0.95, "top_k": 64}
        ),
        "root": model_id,
    }

def models_payload():
    now = int(time.time())
    data = [model_card(mid, now) for mid in MODEL_IDS]
    return {"object": "list", "data": data, "models": [{"name": m["id"], "description": "Splash profile", "release_date": ""} for m in data]}

def _norm_effort(value):
    if isinstance(value, str):
        value = value.strip().lower()
        return value or None
    return None

def _reasoning_choice(body):
    """Return (explicit_enable, effort).

    Reasoning is suppressed by default. It is enabled only by an explicit
    positive effort (minimal/low/medium/high/xhigh/max), enable_thinking=true,
    or thinking.type=enabled. Explicit none/off/false/disabled always wins.
    When no effort is supplied, low is used.
    """
    ctk = body.get("chat_template_kwargs")
    ctk = ctk if isinstance(ctk, dict) else {}
    reasoning = body.get("reasoning")
    reasoning = reasoning if isinstance(reasoning, dict) else {}
    thinking = body.get("thinking")
    thinking = thinking if isinstance(thinking, dict) else {}

    efforts = [_norm_effort(body.get("reasoning_effort")),
               _norm_effort(ctk.get("reasoning_effort")),
               _norm_effort(reasoning.get("effort"))]
    positives = [e for e in efforts if e in VALID_EFFORTS]
    negatives = [e for e in efforts if e in ("none", "off")]

    enable_flags = []
    for value in (body.get("enable_thinking"), ctk.get("enable_thinking")):
        if value is True:
            enable_flags.append(True)
        elif value is False:
            enable_flags.append(False)
    if thinking.get("type") == "enabled":
        enable_flags.append(True)
    elif thinking.get("type") == "disabled":
        enable_flags.append(False)

    # Any explicit off/none (or an enable_thinking false) suppresses.
    if negatives or any(flag is False for flag in enable_flags):
        return False, INSTRUCT_DEFAULT_EFFORT
    if positives or any(flag is True for flag in enable_flags):
        return True, (positives[0] if positives else INSTRUCT_DEFAULT_EFFORT)
    # No explicit request to think -> suppress by default.
    return False, INSTRUCT_DEFAULT_EFFORT

def rewrite_instruct_body(path, body):
    explicit_enable, effort = _reasoning_choice(body)
    suppress = not explicit_enable
    # Temperature: keep what the client sent (including 0); default only if absent.
    if body.get("temperature") is None:
        body["temperature"] = INSTRUCT_TEMP
    body["top_p"] = INSTRUCT_TOP_P
    body["top_k"] = INSTRUCT_TOP_K
    ctk = body.get("chat_template_kwargs")
    if isinstance(ctk, dict):
        ctk["reasoning_effort"] = effort
        ctk.pop("enable_thinking", None)
    body.pop("enable_thinking", None)
    # Muse Glimmer always reasons; its template has no off switch. Splash's
    # top-level thinking_token_budget is the engine-level cap (0 = no reasoning).
    # A zero budget also suppresses tool calls, so tool-bearing requests keep the
    # budget unset and reason briefly instead.
    if body.get("tools"):
        body.pop("thinking_token_budget", None)
    elif suppress:
        body["thinking_token_budget"] = INSTRUCT_THINKING_BUDGET
    elif body.get("thinking_token_budget") == 0:
        body.pop("thinking_token_budget", None)

    if path.startswith("/v1/messages"):
        # Anthropic Messages: adaptive thinking reasons at output_config.effort.
        body["thinking"] = {"type": "adaptive"}
        oc = body.get("output_config")
        if not isinstance(oc, dict):
            oc = {}
        oc["effort"] = effort
        body["output_config"] = oc
    elif path.startswith("/v1/responses"):
        reasoning = body.get("reasoning")
        if not isinstance(reasoning, dict):
            reasoning = {}
        reasoning["effort"] = effort
        body["reasoning"] = reasoning
        body.pop("reasoning_effort", None)
    else:
        # Chat Completions, Completions.
        body["reasoning_effort"] = effort
    return body

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MuseGlimmerProfiles/1.0"

    def log_message(self, fmt, *args):
        sys.stdout.write("%s - %s\n" % (self.address_string(), fmt % args))
        sys.stdout.flush()

    def _send_json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code, message, etype="invalid_request_error", ecode=None):
        self._send_json(code, {"error": {"message": message, "type": etype, "code": ecode}})

    def _read_body(self):
        length = self.headers.get("Content-Length")
        if not length:
            return b""
        try:
            return self.rfile.read(int(length))
        except Exception:
            return b""

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/v1/models", "/models"):
            self._send_json(200, models_payload())
            return
        root_models = path.startswith("/models/")
        if path.startswith("/v1/models/") or root_models:
            mid = path[len("/v1/models/"):] if path.startswith("/v1/models/") else path[len("/models/"):]
            if mid in MODEL_IDS:
                self._send_json(200, model_card(mid, int(time.time())))
            else:
                self._error(404, f"model '{mid}' not found", ecode="model_not_found")
            return
        if path == "/":
            self._send_json(200, {"object": "service", "service": "muse-glimmer-profiles", "models": list(MODEL_IDS)})
            return
        self._forward("GET", path)

    def do_POST(self):
        raw = self._read_body()
        req_path = urlsplit(self.path).path
        # Hermes (and other clients) may treat a base URL without /v1 as root:
        # after GET /models succeeds it POSTs /chat/completions at the root.
        path = {
            "/chat/completions": "/v1/chat/completions",
            "/responses": "/v1/responses",
            "/completions": "/v1/completions",
            "/messages": "/v1/messages",
        }.get(req_path, req_path)
        payload = None
        if path in ("/v1/chat/completions", "/v1/responses", "/v1/completions", "/v1/messages"):
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except Exception as e:
                self._error(400, f"invalid JSON body: {e}")
                return
            if not isinstance(payload, dict):
                self._error(400, "JSON body must be an object")
                return
            requested = payload.get("model")
            if requested is None or requested == "":
                requested = THINKING
                payload["model"] = requested
            if requested not in MODEL_IDS:
                self._error(404, f"model '{requested}' not found; use one of {list(MODEL_IDS)}", ecode="model_not_found")
                return
            if requested == INSTRUCT:
                payload = rewrite_instruct_body(path, payload)
            payload["model"] = UPSTREAM_MODEL
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._forward("POST", path, raw)

    def _forward(self, method, path, body=None):
        headers = {}
        for k, v in self.headers.items():
            kl = k.lower()
            if kl in HOP_BY_HOP or kl == "host":
                continue
            headers[k] = v
        if body is not None:
            headers["Content-Length"] = str(len(body))
        conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=3600)
        try:
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
        except Exception as e:
            try:
                conn.close()
            except Exception:
                pass
            self._error(502, f"upstream splash error: {e}", etype="upstream_error")
            return
        try:
            ctype = (resp.getheader("Content-Type") or "").lower()
            is_sse = ctype.startswith("text/event-stream")
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() in HOP_BY_HOP:
                    continue
                self.send_header(k, v)
            if is_sse:
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    for line in resp:
                        if not line:
                            continue
                        self.wfile.write(f"{len(line):X}\r\n".encode("ascii"))
                        self.wfile.write(line)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
            else:
                data = resp.read()
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if data:
                    self.wfile.write(data)
        finally:
            try:
                conn.close()
            except Exception:
                pass

def main():
    srv = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)
    srv.daemon_threads = True
    print(f"Muse Glimmer profiles proxy on http://{LISTEN_HOST}:{LISTEN_PORT} -> Splash {UPSTREAM_HOST}:{UPSTREAM_PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

if __name__ == "__main__":
    main()
