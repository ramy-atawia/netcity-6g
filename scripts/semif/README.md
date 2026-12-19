# SemIf decision smoke test + live coach server (NetCity)

[SemIf](https://github.com/TheoLeeCJ/SemIf-OpenJev) (formerly OpenJev) reads **typed option probabilities** from an open LM in one forward pass — no generated JSON.

The **live game coach** is SemIf-only (no heuristic ranking). Start the server, then open NetCity; recommendations appear as a confirm/deny popup on the target grid cell.

```bash
git clone --depth 1 https://github.com/TheoLeeCJ/SemIf-OpenJev.git /tmp/SemIf
# venv with CPU torch + transformers (see below)
SEMIF_DIR=/tmp/SemIf /tmp/semif-venv/bin/python scripts/semif/semif_server.py --port 9876
# Next app proxies POST /api/coach/decide → http://127.0.0.1:9876/v1/decide
# Optional: SEMIF_BASE_URL=http://127.0.0.1:9876
```

This folder also smoke-tests SemIf on **NetCity coach** scenarios (service vs wait vs build).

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

## Optimality analysis (12 scenarios)

Compares SemIf’s choice to a NetCity **economics oracle** (service/build costs, wear² outage hazard, cash buffer, sensible-bot rules):

```bash
SEMIF_DIR=/tmp/SemIf python scripts/semif/analyze_semif_optimality.py
```

Writes `optimality-report.md` and `optimality-results.json`. On CPU `Qwen3-0.6B` expect modest match rates (method works; small model is the quality floor).

## Prompt / context A/B

```bash
SEMIF_DIR=/tmp/SemIf python scripts/semif/prompt_ab_experiment.py
```

On `Qwen3-0.6B`, **`J_prod_shortlist_rich_policy_system`** lifted exact match from ~25% → **75%** and cut infeasible picks to **0** by:
1. dropping unaffordable options before SemIf runs,
2. rich operator briefing in `state`,
3. explicit policy in `question`,
4. optional NetCity system prompt (forks SemIf’s frozen default).

See `prompt-ab-report.md`.

## Self-host / larger models

On a machine with a GPU, point at SemIf’s pinned 4B model:

```bash
CUDA_VISIBLE_DEVICES=0 SEMIF_MODEL=Qwen/Qwen3.5-4B \
  SEMIF_DIR=/tmp/SemIf python scripts/semif/smoke_semif_netcity.py \
  --revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a
```

Or use SemIf’s own CLI: `semif-score --mode direct ... --input scripts/semif/netcity-decisions.jsonl`.
