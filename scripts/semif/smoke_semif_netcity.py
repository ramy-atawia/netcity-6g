#!/usr/bin/env python3
"""Smoke-test SemIf (semantic-if) decisions on NetCity coach scenarios.

Uses TheoLeeCJ/SemIf's direct logit readout on CPU with Qwen3-0.6B
(same path as Meanblock/JEV-CPU). No text generation — one forward pass
reads option-letter probabilities.

Setup (once):
  git clone --depth 1 https://github.com/TheoLeeCJ/SemIf-OpenJev.git /tmp/SemIf
  python3 -m venv /tmp/semif-venv && . /tmp/semif-venv/bin/activate
  pip install --index-url https://download.pytorch.org/whl/cpu torch
  pip install transformers accelerate huggingface-hub safetensors tokenizers

Run:
  SEMIF_DIR=/tmp/SemIf /tmp/semif-venv/bin/python scripts/semif/smoke_semif_netcity.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FIXTURE = HERE / "netcity-decisions.jsonl"


def find_semif_src() -> Path:
    candidates = [
        os.environ.get("SEMIF_DIR"),
        "/tmp/SemIf",
        str(HERE / "SemIf"),
    ]
    for base in candidates:
        if not base:
            continue
        src = Path(base) / "src"
        if (src / "semif_phase1").is_dir():
            return src
    raise SystemExit(
        "SemIf source not found. Clone https://github.com/TheoLeeCJ/SemIf-OpenJev "
        "and set SEMIF_DIR to that checkout (must contain src/semif_phase1)."
    )


def load_rows(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows.append(json.loads(line))
    if not rows:
        raise SystemExit(f"No decisions in {path}")
    return rows


def load_model(model: str, revision: str):
    import torch
    import transformers
    from semif_phase1.direct import score as direct_score  # noqa: F401 — import check

    common: dict = {"trust_remote_code": False}
    if revision and revision != "main":
        common["revision"] = revision
    print(f"[load] {model} @ {revision} (CPU float32)", flush=True)
    t0 = time.perf_counter()
    config = transformers.AutoConfig.from_pretrained(model, **common)
    tokenizer = transformers.AutoTokenizer.from_pretrained(model, **common)
    m = transformers.AutoModelForCausalLM.from_pretrained(
        model,
        config=config,
        dtype=torch.float32,
        low_cpu_mem_usage=True,
        **common,
    )
    m.eval()
    meta = {
        "source": model,
        "revision": revision,
        "dtype": "float32",
        "device": "cpu",
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
    }
    print(
        f"[load] ok in {time.perf_counter() - t0:.1f}s "
        f"({sum(p.numel() for p in m.parameters()) / 1e9:.2f}B params)",
        flush=True,
    )
    return m, tokenizer, meta


def main() -> int:
    ap = argparse.ArgumentParser(description="SemIf NetCity decision smoke test")
    ap.add_argument("--input", type=Path, default=DEFAULT_FIXTURE)
    ap.add_argument("--model", default=os.environ.get("SEMIF_MODEL", "Qwen/Qwen3-0.6B"))
    ap.add_argument("--revision", default=os.environ.get("QWEN_REV", "main"))
    ap.add_argument("--out", type=Path, default=HERE / "smoke-results.jsonl")
    args = ap.parse_args()

    src = find_semif_src()
    sys.path.insert(0, str(src))
    from semif_phase1.direct import score as direct_score

    rows = load_rows(args.input)
    model, tokenizer, meta = load_model(args.model, args.revision)

    expected = {
        "service-macro-urgent": {"prefer": {"wait_earn", "service_macro"}, "avoid": {"build_more"}},
        "service-when-affordable": {"prefer": {"service_macro"}, "avoid": {"wait", "build_macro"}},
        "build-vs-wait": {"prefer": {"build_small", "build_macro"}, "avoid": {"service"}},
    }

    results = []
    ok_checks = 0
    print(f"\n[run] {len(rows)} NetCity decisions via SemIf direct logits\n", flush=True)

    for row in rows:
        t0 = time.perf_counter()
        out = direct_score(model, tokenizer, row, meta)
        elapsed = time.perf_counter() - t0
        pairs = sorted(zip(out["option_ids"], out["probabilities"]), key=lambda x: -x[1])
        winner = pairs[0][0]
        record = {
            "id": row["id"],
            "choice": winner,
            "probabilities": {oid: round(p, 4) for oid, p in pairs},
            "forward_seconds": round(out["forward_seconds"], 3),
            "wall_seconds": round(elapsed, 3),
            "input_tokens": out["input_tokens"],
            "probability_status": out.get("probability_status"),
            "model": meta,
        }
        results.append(record)

        print(f"=== {row['id']} ===")
        print(f"  choice: {winner}")
        for oid, p in pairs:
            bar = "█" * max(1, int(p * 24))
            mark = " ←" if oid == winner else ""
            print(f"  {oid:16s} {p * 100:5.1f}% {bar}{mark}")
        print(f"  ({out['forward_seconds']:.2f}s forward, {out['input_tokens']} tok)\n")

        check = expected.get(row["id"])
        if check:
            if winner in check["prefer"] and winner not in check["avoid"]:
                ok_checks += 1
                print(f"  check: PASS (sensible for NetCity coach)\n")
            else:
                print(
                    f"  check: WEAK — preferred {sorted(check['prefer'])}, "
                    f"avoid {sorted(check['avoid'])}; got {winner}\n"
                )

    args.out.write_text("\n".join(json.dumps(r) for r in results) + "\n")
    print(f"[write] {args.out}")
    print(f"[summary] {ok_checks}/{len(expected)} scenarios matched sensible preference")
    print(
        "Note: Qwen3-0.6B is SemIf's accuracy floor (~44% authored BA). "
        "A pass here means the SemIf path works for NetCity-shaped state; "
        "upgrade to Qwen3.5-4B (GPU) for production coach quality."
    )
    # Smoke success = SemIf ran end-to-end and wrote results (not perfect accuracy).
    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
