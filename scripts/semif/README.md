# SemIf decision smoke test (NetCity)

[SemIf](https://github.com/TheoLeeCJ/SemIf-OpenJev) (formerly OpenJev) reads **typed option probabilities** from an open LM in one forward pass — no generated JSON.

This folder smoke-tests that path on **NetCity coach** scenarios (service vs wait vs build).

## Why CPU 0.6B here

This Cloud Agent VM has no NVIDIA GPU. We use `Qwen/Qwen3-0.6B` on CPU (same approach as [JEV-CPU](https://huggingface.co/Meanblock/JEV-CPU)). That proves the **API/shape** works; quality scales with model size (4B on GPU is SemIf’s stronger baseline).

## Run

```bash
git clone --depth 1 https://github.com/TheoLeeCJ/SemIf-OpenJev.git /tmp/SemIf
python3 -m venv /tmp/semif-venv && . /tmp/semif-venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install transformers accelerate huggingface-hub safetensors tokenizers

SEMIF_DIR=/tmp/SemIf python scripts/semif/smoke_semif_netcity.py
```

Fixture: `netcity-decisions.jsonl`. Results: `smoke-results.jsonl`.

## Self-host / larger models

On a machine with a GPU, point at SemIf’s pinned 4B model:

```bash
CUDA_VISIBLE_DEVICES=0 SEMIF_MODEL=Qwen/Qwen3.5-4B \
  SEMIF_DIR=/tmp/SemIf python scripts/semif/smoke_semif_netcity.py \
  --revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a
```

Or use SemIf’s own CLI: `semif-score --mode direct ... --input scripts/semif/netcity-decisions.jsonl`.
