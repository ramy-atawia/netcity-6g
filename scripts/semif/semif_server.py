#!/usr/bin/env python3
"""SemIf-only decision HTTP server for NetCity coach.

POST /v1/decide  { state, question, options[{id,description}], system? }
GET  /health

Requires SEMIF_DIR (TheoLeeCJ/SemIf checkout) and a transformers-capable venv.
Default model: Qwen/Qwen3-0.6B on CPU. No heuristic ranking — SemIf direct logits only.

  SEMIF_DIR=/tmp/SemIf /tmp/semif-venv/bin/python scripts/semif/semif_server.py --port 9876
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent

DEFAULT_SYSTEM = (
    "Apply the supplied criterion to the supplied evidence. Choose exactly one listed option. "
    "Respond with only its uppercase letter, with no explanation or reasoning."
)

NETCITY_SYSTEM = (
    "You are a NetCity network-operator decision model. Apply the criterion to the evidence. "
    "Rules: (1) Never choose an action that costs more cash than available. "
    "(2) If a site is DOWN or wear >= 0.6 and service is affordable while keeping a $20,000 cash "
    "buffer, prefer servicing that site. (3) If cash cannot cover needed service, prefer wait/earn "
    "or sell for liquidity — do not build. (4) With healthy cash and low wear, prefer building a "
    "small cell over an expensive macro. Choose exactly one listed option letter only."
)

_lock = threading.Lock()
_model = None
_tokenizer = None
_meta: dict = {}
_model_name = ""


def find_semif_src() -> Path:
    for base in (os.environ.get("SEMIF_DIR"), "/tmp/SemIf", str(HERE / "SemIf")):
        if base and (Path(base) / "src" / "semif_phase1").is_dir():
            return Path(base) / "src"
    raise SystemExit("SemIf not found; set SEMIF_DIR")


def load_model(name: str, revision: str) -> None:
    global _model, _tokenizer, _meta, _model_name
    import torch
    import transformers

    common: dict = {"trust_remote_code": False}
    if revision and revision != "main":
        common["revision"] = revision
    print(f"[semif] loading {name} @ {revision} (CPU float32)", flush=True)
    t0 = time.perf_counter()
    config = transformers.AutoConfig.from_pretrained(name, **common)
    _tokenizer = transformers.AutoTokenizer.from_pretrained(name, **common)
    _model = transformers.AutoModelForCausalLM.from_pretrained(
        name, config=config, dtype=torch.float32, low_cpu_mem_usage=True, **common
    )
    _model.eval()
    _meta = {
        "source": name,
        "revision": revision,
        "dtype": "float32",
        "device": "cpu",
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
    }
    _model_name = name
    print(f"[semif] ready in {time.perf_counter() - t0:.1f}s", flush=True)


def decide(body: dict) -> dict:
    import semif_phase1.core as core
    from semif_phase1.direct import score as direct_score

    state = body.get("state")
    question = body.get("question")
    options = body.get("options")
    if not state or not isinstance(question, str) or not isinstance(options, list) or len(options) < 2:
        raise ValueError("Need state, question, and at least 2 options")
    for opt in options:
        if not isinstance(opt, dict) or "id" not in opt or "description" not in opt:
            raise ValueError("Each option needs id and description")

    system = body.get("system") or os.environ.get("SEMIF_SYSTEM") or NETCITY_SYSTEM
    if system == "default":
        system = DEFAULT_SYSTEM

    row = {
        "id": str(body.get("id") or "netcity"),
        "state": state,
        "question": question,
        "options": [{"id": str(o["id"]), "description": str(o["description"])} for o in options],
    }

    with _lock:
        core.DIRECT_SYSTEM = system
        out = direct_score(_model, _tokenizer, row, _meta)

    pairs = sorted(zip(out["option_ids"], out["probabilities"]), key=lambda x: -x[1])
    return {
        "choice": pairs[0][0],
        "probabilities": {a: round(float(b), 6) for a, b in pairs},
        "confidence": round(float(pairs[0][1]), 6),
        "forward_seconds": round(out["forward_seconds"], 3),
        "input_tokens": out["input_tokens"],
        "model": _meta,
        "prompt_version": out.get("prompt_version"),
        "engine": "semif-direct",
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[semif-http] " + (fmt % args) + "\n")

    def _send(self, code: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.write = getattr(self, "wfile").write
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/health", "/v1/health"):
            self._send(
                200,
                {
                    "ok": True,
                    "engine": "semif-direct",
                    "model": _model_name,
                    "ready": _model is not None,
                },
            )
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path not in ("/v1/decide", "/decide"):
            self._send(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 2_000_000:
            self._send(400, {"error": "bad_body"})
            return
        try:
            body = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid_json"})
            return
        try:
            result = decide(body)
            self._send(200, result)
        except ValueError as exc:
            self._send(400, {"error": "invalid_request", "detail": str(exc)})
        except Exception as exc:  # noqa: BLE001 — surface to coach UI
            self._send(500, {"error": "semif_failed", "detail": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("SEMIF_BIND", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEMIF_PORT", "9876")))
    ap.add_argument("--model", default=os.environ.get("SEMIF_MODEL", "Qwen/Qwen3-0.6B"))
    ap.add_argument("--revision", default=os.environ.get("QWEN_REV", "main"))
    args = ap.parse_args()

    sys.path.insert(0, str(find_semif_src()))
    load_model(args.model, args.revision)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[semif] listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
