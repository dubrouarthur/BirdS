"""What a code turn of Bird 35B Fast sends to its model, measured offline: the system message, the tools, the turn's
message, in characters and in tokens (the « lean » arm of birds/harness/codearms.py is measured with it).

The real web stack (create_app_from_env, the same code as the app) is pointed at a local stand-in of the endpoint
that records every request and answers a short page: no model is called (the research the app does for a subject
still goes through its egress guard, as in production). The request of
the turn's main answer (the one that offers the tools) is split into its parts. Tokens: ``--tokenize URL`` asks a
llama-server's own ``/tokenize`` (exact, no generation; one short request per part), else characters / 3.

    .venv/bin/python scripts/code_prompt_size.py                       # today's prompt
    BIRD_CODE_ARMS=lean .venv/bin/python scripts/code_prompt_size.py   # the lean arm
    .venv/bin/python scripts/code_prompt_size.py --tokenize https://…/ --out docs/measures/x.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ASKS = {
    "fr": "Crée un mini-jeu en three.js : un vaisseau qui évite des astéroïdes, avec un score",
    "en": "Make a three.js mini game: a ship dodging asteroids, with a score",
}
PAGE = ("Voici le jeu.\n\n```html index.html\n<!doctype html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\">"
        "<title>Jeu</title></head><body><canvas id=\"c\"></canvas><script>const c=document.getElementById('c');"
        "</script></body></html>\n```\n")  # fmt: skip


class _Stand(BaseHTTPRequestHandler):
    bodies: list = []

    def log_message(self, *a):  # quiet
        pass

    def _json(self, obj, code=200):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path.endswith("/models"):
            return self._json({"data": [{"id": "bird-35b-fast"}, {"id": "bird-test"}]})
        return self._json({"default_generation_settings": {"n_ctx": 32768}})

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        _Stand.bodies.append((self.path, body))
        tools = bool(body.get("tools")) or "<tools>" in str(body.get("prompt") or "")
        text = PAGE if tools else "{}"
        if tools and str(body.get("prompt") or "").rstrip().endswith("<think>"):
            text = "Je fais une page.</think>" + text  # a reasoning, closed, then the page
        if self.path.endswith("/chat/completions"):
            return self._json({"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        return self._json({"choices": [{"text": text, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


def _tokens(text: str, url: str) -> int:
    if not url:
        return round(len(text) / 3)
    import httpx

    r = httpx.post(url.rstrip("/") + "/tokenize", json={"content": text},
                   headers={"Authorization": "Bearer " + os.environ.get("BIRD_TOKENIZE_KEY", "proxy-injected")},
                   timeout=60)  # fmt: skip
    r.raise_for_status()
    return len(r.json().get("tokens") or [])


def _parts(prompt: str) -> dict[str, str]:
    """The rendered raw prompt of the 35B template cut into its parts (system with its tools block, each turn)."""
    out: dict[str, str] = {}
    blocks = prompt.split("<|im_start|>")
    for i, b in enumerate(x for x in blocks if x):
        role = b.split("\n", 1)[0].strip()
        key = f"{i:02d}_{role}"
        if role == "system" and "<tools>\n" in b:
            head, _, rest = b.partition("<tools>\n")
            tools, _, tail = rest.partition("</tools>\n")
            out[key + "_text"] = head + tail
            out[key + "_tools"] = "<tools>\n" + tools + "</tools>\n"
        else:
            out[key] = b
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="fr", choices=("fr", "en"))
    ap.add_argument("--tokenize", default="", help="a llama-server base URL (no /v1): its /tokenize counts exactly")
    ap.add_argument("--out", default="")
    ap.add_argument("--dump", default="", help="write the main prompt here")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Stand)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/v1"
    for k, v in {"BIRD_BASE_URL": base, "BIRD_MODEL": "bird-test", "BIRD_API_KEY": "x", "BIRD_RATE_LIMIT": "0",
                 "BIRD_MODEL_35B_FAST_BASE_URL": base, "BIRD_MODEL_35B_FAST": "bird-35b-fast",
                 "BIRD_MODEL_35B_FAST_API_KEY": "x", "BIRD_MODEL_35B_FAST_ROUTE": "raw",
                 "BIRD_MODEL_35B_FAST_CONTEXT": "32768"}.items():  # fmt: skip
        os.environ[k] = v
    from fastapi.testclient import TestClient

    from birds.harness import codearms
    from birds.web.entry import create_app_from_env

    with TestClient(create_app_from_env()) as client:
        r = client.post("/api/chat", json={"messages": [{"role": "user", "content": ASKS[a.lang]}], "lang": a.lang,
                                           "model": "bird-35b-fast", "reflexion": "auto"},
                        headers={"Accept": "text/event-stream", "X-Bird-Lang": a.lang})  # fmt: skip
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    main_calls = [(p, b) for p, b in _Stand.bodies if b.get("tools") or "<tools>" in str(b.get("prompt") or "")]
    if not main_calls:
        print("no main answer was asked; events:", [e.get("type") for e in events][:30])
        return 1
    path, body = main_calls[0]
    prompt = str(body.get("prompt") or "")
    parts = _parts(prompt)
    sizes = {k: {"chars": len(v), "tokens": _tokens(v, a.tokenize)} for k, v in parts.items()}
    total = {"chars": len(prompt), "tokens": _tokens(prompt, a.tokenize)}
    canvas = any(e.get("type") == "canvas" for e in events)
    report = {"arms": sorted(codearms.active()), "lang": a.lang, "route": path, "canvas_turn": canvas,
              "model": body.get("model"), "tokens_by": "llama-server /tokenize" if a.tokenize else "chars/3",
              "total": total, "parts": sizes, "requests": len(_Stand.bodies),
              "max_tokens": body.get("max_tokens")}  # fmt: skip
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.dump:
        Path(a.dump).write_text(prompt, encoding="utf-8")
    srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
