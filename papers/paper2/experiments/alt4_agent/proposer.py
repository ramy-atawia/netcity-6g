"""Proposal generator for Alternative 4.

Default: deterministic heuristic + seeded random-feasible proposals.
No LLM API key is assumed. If OPENAI_API_KEY / ANTHROPIC_API_KEY /
LLM_API_KEY is present, an optional LLM path may be attempted, but the
campaign still seeds the proposal stream so results stay reproducible;
LLM failures fall back to the heuristic stream.

Fixed proposal budget per run: PROPOSAL_BUDGET (see NOTES.md).
"""

from __future__ import annotations

import os
from typing import Any, Iterator

import numpy as np

from .twin import AnalyticalTwin

# Fixed budget of x_t proposals scored by the twin per run / condition stream.
PROPOSAL_BUDGET = 64


def _llm_key_available() -> bool:
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LLM_API_KEY", "GROQ_API_KEY"):
        if os.environ.get(name):
            return True
    return False


class Proposer:
    """Seeded proposer with a hard proposal budget."""

    def __init__(self, twin: AnalyticalTwin, seed: int, budget: int = PROPOSAL_BUDGET):
        self.twin = twin
        self.seed = int(seed)
        self.budget = int(budget)
        self.rng = np.random.default_rng(self.seed)
        self.llm_attempted = False
        self.llm_used = False
        self.mode = "heuristic_random"

    def propose_all(self) -> list[dict[str, Any]]:
        """Return exactly `budget` proposals (may include intentionally invalid)."""
        proposals: list[dict[str, Any]] = []
        # A few structured invalid proposals so C can count them separately.
        proposals.extend(self._invalid_templates())
        # Heuristic densification ladder (tech-leaning and cash-leaning).
        proposals.extend(self._heuristic_templates())
        # Fill remaining with seeded random (mostly well-formed) proposals.
        while len(proposals) < self.budget:
            proposals.append(self._random_proposal())
        proposals = proposals[: self.budget]

        if _llm_key_available():
            self.llm_attempted = True
            # Optional: leave a marker; do not call a remote LLM in-campaign
            # (non-reproducible). Documented in NOTES.md.
            self.llm_used = False
            self.mode = "heuristic_random_llm_key_present_unused"

        return proposals

    def iter_proposals(self) -> Iterator[dict[str, Any]]:
        yield from self.propose_all()

    def _invalid_templates(self) -> list[dict[str, Any]]:
        return [
            {"build": {"not_a_site": 1}, "power_frac": 1.0, "spectrum_split": [0.5, 0.5]},
            {"build": {"macro_0": 2}, "power_frac": 1.0, "spectrum_split": [0.5, 0.5]},
            {"build": {}, "power_frac": 1.0, "spectrum_split": [0.8, 0.8]},
        ]

    def _heuristic_templates(self) -> list[dict[str, Any]]:
        """Cover sparse / moderate / aggressive densification and radio knobs."""
        twin = self.twin
        installable = [s for s in twin.candidate_ids if s not in twin.cfg["initial"]["installed"]]
        smalls = [s for s in installable if s.startswith("small_")]
        subthz = [s for s in installable if s.startswith("subthz_")]
        out: list[dict[str, Any]] = []

        def pack(build_ids: list[str], power: float, split: list[float], hyst: float = 3.0, ttt: float = 0.16) -> dict:
            return {
                "build": {sid: 1 for sid in build_ids},
                "power_frac": power,
                "spectrum_split": list(split),
                "hysteresis_db": hyst,
                "ttt_s": ttt,
            }

        # Sparse: no new sites (cash-cheap; often rate-fail as demand grows).
        for power in twin.power_levels:
            for split in twin.spectrum_splits:
                out.append(pack([], power, split))

        # Moderate: one or two small cells.
        for k in (1, 2):
            ids = smalls[:k]
            for power in (0.5, 0.75, 1.0):
                for split in twin.spectrum_splits:
                    out.append(pack(ids, power, split, hyst=3.0, ttt=0.16))

        # Aggressive tech: many small + sub-THz (rate-ok, cash pressure).
        # Include affordable-but-OPEX-heavy packs so Condition A can cash-fail.
        for k_s, k_z in ((2, 2), (3, 1), (3, 2), (3, 3), (3, 4), (4, 4)):
            ids = smalls[: min(k_s, len(smalls))] + subthz[: min(k_z, len(subthz))]
            out.append(pack(ids, 1.0, [0.7, 0.3], hyst=2.0, ttt=0.08))
            out.append(pack(ids, 0.75, [0.5, 0.5], hyst=3.0, ttt=0.16))
            out.append(pack(ids, 1.0, [0.5, 0.5], hyst=1.0, ttt=0.04))

        # Staggered multi-day builds (spread CAPEX).
        if smalls:
            days = []
            for d in range(twin.horizon):
                b = {}
                if d == 0 and len(smalls) >= 1:
                    b[smalls[0]] = 1
                if d == max(1, twin.horizon // 3) and len(smalls) >= 2:
                    b[smalls[1]] = 1
                if d == max(2, 2 * twin.horizon // 3) and len(subthz) >= 1:
                    b[subthz[0]] = 1
                days.append(
                    {
                        "build": b,
                        "power_frac": 0.75,
                        "spectrum_split": [0.7, 0.3],
                        "hysteresis_db": 3.0,
                        "ttt_s": 0.16,
                    }
                )
            out.append({"days": days})

        # Sell a site (salvage) — rarely helpful but explores cash map.
        if "small_0" in twin.cfg["initial"]["installed"]:
            out.append(
                pack([], 1.0, [0.5, 0.5])
                | {"build": {"small_0": -1}}
            )

        return out

    def _random_proposal(self) -> dict[str, Any]:
        twin = self.twin
        installable = [s for s in twin.candidate_ids if s not in twin.cfg["initial"]["installed"]]
        n_add = int(self.rng.integers(0, min(5, len(installable) + 1)))
        chosen = list(self.rng.choice(installable, size=n_add, replace=False)) if n_add else []
        # Occasional sell of an installed non-macro site.
        build = {sid: 1 for sid in chosen}
        if self.rng.random() < 0.05:
            sellable = [s for s in twin.cfg["initial"]["installed"] if s != "macro_0"]
            if sellable:
                build[str(self.rng.choice(sellable))] = -1
        power = float(self.rng.choice(twin.power_levels))
        split = list(twin.spectrum_splits[int(self.rng.integers(0, len(twin.spectrum_splits)))])
        hyst = float(self.rng.choice([1.0, 2.0, 3.0, 4.0, 6.0]))
        ttt = float(self.rng.choice([0.04, 0.08, 0.16, 0.32]))
        return {
            "build": build,
            "power_frac": power,
            "spectrum_split": split,
            "hysteresis_db": hyst,
            "ttt_s": ttt,
        }
