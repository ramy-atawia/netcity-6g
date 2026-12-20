"""Fixed candidate grid: build subsets × power levels × spectrum splits."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Any, Iterator

from .geometry import Geometry


@dataclass(frozen=True)
class Candidate:
    """One closed-form plan held over the horizon (day-0 build, fixed fast controls)."""

    build_ids: tuple[str, ...]  # additional sites built on day 0
    power_frac: float
    spectrum: tuple[float, float]  # (eMBB, URLLC)
    cid: int

    def installed_set(self, geom: Geometry) -> list[str]:
        base = [s.sid for s in geom.sites if s.initially_installed]
        return sorted(set(base) | set(self.build_ids))

    def build_schedule(self, horizon: int) -> list[dict[str, int]]:
        day0 = {sid: 1 for sid in self.build_ids}
        return [day0] + [{} for _ in range(max(horizon - 1, 0))]


def _optional_sites(geom: Geometry) -> list[str]:
    return [s.sid for s in geom.sites if not s.initially_installed]


def build_candidate_grid(geom: Geometry, cfg: dict[str, Any], *, max_extra: int = 2) -> list[Candidate]:
    """Enumerate a fixed short list (S1) or slightly larger sets for other scenarios.

    S1_short_list: at most `max_extra` additional builds.
    S2/S3: allow one more extra site in the subset size.
    """
    scenario = cfg.get("scenario", "S1_short_list")
    if scenario == "S1_short_list":
        max_extra = 2
    elif scenario == "S2_long_horizon":
        max_extra = 3
    else:
        max_extra = 3

    optional = _optional_sites(geom)
    powers = [float(p) for p in cfg["power_levels"]]
    splits = [tuple(float(x) for x in s) for s in cfg["spectrum_splits"]]

    build_sets: list[tuple[str, ...]] = [()]
    for k in range(1, min(max_extra, len(optional)) + 1):
        for combo in combinations(optional, k):
            build_sets.append(tuple(sorted(combo)))

    # Always include cash-stressing densification menus (still a fixed short list).
    # Full optional set can exceed initial K (I+_t <= K_t), which is required for H1.
    extras = [
        tuple(sorted(optional)),
        tuple(sorted(s for s in optional if s.startswith("small_"))),
        tuple(sorted(s for s in optional if s.startswith("subthz_"))),
    ]
    for e in extras:
        if e and e not in build_sets:
            build_sets.append(e)

    out: list[Candidate] = []
    cid = 0
    for builds in build_sets:
        for p in powers:
            for sp in splits:
                out.append(Candidate(build_ids=builds, power_frac=p, spectrum=sp, cid=cid))
                cid += 1
    return out


def iter_candidates(cands: list[Candidate]) -> Iterator[Candidate]:
    yield from cands
