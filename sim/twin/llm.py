"""Optional local LLM (default: Qwen3 4B Instruct via Ollama's OpenAI-compatible API).

The endpoint and model come from the environment only (LLM_BASE_URL, LLM_MODEL),
never from requests. When the server is unreachable every caller gets None and
the advisor falls back to its built-in explanations.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
MODEL = os.environ.get("LLM_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
ENABLED = os.environ.get("LLM_DISABLED") != "1"
TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "170"))

SYSTEM = (
    "You are the Network Advisor of a 6G network digital twin (O-RAN, 3GPP). "
    "Answer in plain English for a network operator, at most 3 short sentences, no markdown, no lists. "
    "Only use facts given in the context; say so if something is not in it."
)


def _strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S)
    return text.strip()


class LocalLLM:
    def __init__(self) -> None:
        self.model = MODEL
        self.base_url = BASE_URL
        self._available: bool | None = None
        self._checked = 0.0
        self._jobs: queue.Queue = queue.Queue(maxsize=32)
        self._busy = threading.Lock()
        self.last_error: str | None = None
        if ENABLED:
            threading.Thread(target=self._worker, daemon=True).start()

    def available(self) -> bool:
        if not ENABLED:
            return False
        if self._available is not None and time.time() - self._checked < 30:
            return self._available
        try:
            with urllib.request.urlopen(f"{self.base_url}/models", timeout=2) as r:
                models = json.load(r).get("data", [])
            ids = {m.get("id") for m in models}
            self._available = self.model in ids
            self.last_error = None if self._available else f"model {self.model} not pulled"
        except Exception as exc:
            self._available = False
            self.last_error = f"no LLM server at {self.base_url} ({type(exc).__name__})"
        self._checked = time.time()
        return self._available

    def status(self) -> dict:
        ok = self.available()
        return {"enabled": ENABLED, "available": ok, "model": self.model, "error": None if ok else self.last_error}

    def complete(self, prompt: str, max_tokens: int = 180) -> str | None:
        if not self.available():
            return None
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM + " /no_think"}, {"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": max_tokens,
            "stream": False,
        }
        req = urllib.request.Request(f"{self.base_url}/chat/completions", data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                data = json.load(r)
            text = _strip_think(data["choices"][0]["message"]["content"] or "")
            return text or None
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
            timed_out = isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)
            self.last_error = f"no answer within {TIMEOUT_S:.0f} s" if timed_out else f"request failed ({type(exc).__name__})"
            return None

    def submit(self, prompt: str, callback, wanted=None, max_tokens: int = 180) -> None:
        """Queue a background completion; callback(text) runs on the worker thread.

        `wanted()` is re-checked just before the job runs so stale work is skipped.
        """
        try:
            self._jobs.put_nowait((prompt, callback, wanted, max_tokens))
        except queue.Full:
            pass

    def ask(self, prompt: str) -> str | None:
        """Interactive question; refuses to queue behind another interactive question."""
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("busy")
        try:
            return self.complete(prompt, max_tokens=220)
        finally:
            self._busy.release()

    def _worker(self) -> None:
        while True:
            prompt, cb, wanted, max_tokens = self._jobs.get()
            while self._busy.locked():
                time.sleep(0.2)
            if wanted is not None and not wanted():
                continue
            text = self.complete(prompt, max_tokens=max_tokens)
            if text:
                try:
                    cb(text)
                except Exception:
                    pass
