# Multi-timescale agentic experimentation

Draft of an IEEE Communications Letters manuscript and the simulation campaign that is supposed to fill its tables.

The letter argues that a high-fidelity network digital twin (NDT) is a budgeted laboratory. An operator agent, a closed-loop NDT controller, should choose what to simulate or emulate, over which horizon, and at which fidelity. A language model writes the experiment specification. A numerical solver searches it. The NDT validates the survivors. The primary motivation is scalability of the NDT (computation, combinatorial search, and dual-timescale decisions from milliseconds to years). The language model's weakness as a numerical optimizer is a supporting reason for the split, not the lead claim.

Three conditions are compared under the same objective and the same budget:

- **A. Exhaustive NDT evaluation** — a fixed grid, high-fidelity NDT only.
- **B. Language model only** — direct configuration proposals, no solver.
- **C. Proposed loop** — multi-timescale specifications, a solver, and NDT fidelity chosen per experiment.

A fixed-fidelity ablation (C-flat) is used only to test whether timescale selection itself saves cost. Result cells in the letter are placeholders.

## What to read

| File | What it is |
|---|---|
| `paper/letter.tex` | The letter. Compile to PDF. |
| `paper/letter.pdf` | Compiled draft, generated from the TeX. |
| `analysis/theory.tex` | Formulation, feasibility checks, and the scalability curves. |
| `analysis/theory.pdf` | Compiled note. |
| `analysis/scalability_curve.py` | Recomputes the curves and the tables in the note. |
| `experiments/validation_plan.md` | The campaign: scales S0–S3, decisions from handover to site deployment, hypotheses H1–H3, and blank result tables. |

The validation plan names the rule that fills each letter table. Numbers move into the letter only after a run meets that rule.

A one-trace pilot of the three options on one 6G pico cell is:

```bash
python3 experiments/pico_s0.py
```

It uses the model in the chat session for options B and C. It does not fill the letter tables. Those tables wait for the 50-run campaign.

## Compile the letter

From `paper/`:

```bash
pdflatex letter.tex
pdflatex letter.tex
```

The second pass settles cross-references.

The analysis note is built from `analysis/`:

```bash
python3 analysis/scalability_curve.py
pdflatex theory.tex
pdflatex theory.tex
```

The curves are exact grid counts for the formulation in the note. They are not NDT measurements, and they do not fill the letter's result tables.

## What is intentionally missing

No simulator is in this repository yet. The first run the plan asks for is a small instance (3 cells, 30 users) whose grid can be exhausted, so exhaustive search has a real reference optimum. Larger scales come after that figure exists.