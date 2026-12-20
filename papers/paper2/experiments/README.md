# Paper 2 TE-NDT campaign

Shared freeze: `campaign_freeze.json` (caps, prices, geometry, 50 seeds).

| Dir | Alternative | Condition set |
|---|---|---|
| `alt1_analytical/` | Analytical stand-in | A / B / C |
| `alt3_wrapper/` | Richer discrete-event radio + cash wrapper | A / B / C |
| `alt4_agent/` | Proposer (LM or heuristic) + twin evaluate API | A / B / C |
| `alt5_couple/` | Search on alt1, confirm on denser TR38.901-style map | A / B / C |

Each alternative writes `results.json` matching `output_schema` in the freeze file.
Do not edit `papers/paper2/paper/letter.tex` TBD cells unless the coordinator asks.
