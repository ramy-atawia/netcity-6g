# Techno-economic network digital twin (TE-NDT) for multi-timescale 6G agents

Draft of an IEEE Communications Letters manuscript. The letter motivates 6G cross-layer agents that need an NDT as an experimental referee before any recommendation is applied. Published radio NDTs typically score only technical models. This letter adds a techno-economic map on the same deployment state so the agent can test impact and trade-offs on both worlds.

The technical map uses published standards for the physical and medium-access layers: 3GPP TR 38.901, resource allocation on the time slot, the EARTH site-energy model, O-RAN for the control split, and SUMO for road traffic. The techno-economic map is a stock-and-flow model of cash, CAPEX, OPEX, rival churn and new-to-market flows, and market share, with densification multipliers for scenario CAPEX. A language-model agent reasons on both maps. A numerical solver accepts a decision only when both constraint sets hold.

Five simulation builds of the twin are analyzed in the letter. The proposed campaign couple is Alternative 5: analytical search (Alternative 1) with standards confirmation (Alternative 2), and an optional language-model proposal layer (Alternative 4) on that couple.

Result cells are blank until that campaign is run. Game prices are frozen scenario parameters, not results of this letter.

## What to read

| File | What it is |
|---|---|
| `paper/letter.tex` | The letter. Compile to PDF. |
| `paper/letter.pdf` | Compiled draft, generated from the TeX. |
| `viewer/` | Optional static HTML wrapper around the PDF. |

## Compile

From `paper/`:

```bash
pdflatex letter.tex
pdflatex letter.tex
```

The second pass settles cross-references.