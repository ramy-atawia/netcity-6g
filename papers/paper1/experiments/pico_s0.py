#!/usr/bin/env python3
"""One-trace pilot of options A, B, and C on one 6G pico cell.

This is not the 50-run campaign. The letter tables stay blank until that
campaign exists. The language-model proposals below were written in the
chat session from the link budget, before this script was executed.

Scenario, from Fu and Wang, arXiv:2403.03492, reduced to one pico cell so
the fast grid can be exhausted:
  60 GHz pico, 100 m coverage, 100 MHz, 30 kHz, 273 resource blocks.
  uRLLC: 1 Mb/s, 20 ms latency, packets of 1000 bits.
  Power: five levels in [0.1, 1] W. Spectrum: four quanta, two slices.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parent
FIG = ROOT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

# Radio and traffic. One pico, four users, one frozen trace.
BW_HZ = 100e6
N0 = 10 ** ((-174 - 30) / 10)  # W/Hz, AWGN density from the 6G scenario
P_LEVELS = np.linspace(0.1, 1.0, 5)
N_QUANTA = 4
R_MIN = 1e6  # b/s
L_CAP = 0.020  # s
PACKET_BITS = 1000
L_REF = L_CAP
E_REF = 1.0
P_REF = 1e-3
# Users 0 and 1 are the nearer slice. Users 2 and 3 are the farther slice.
# Distances are the start of a 2 s path toward the base station at 30 km/h.
D0_M = np.array([15.0, 25.0, 40.0, 55.0])
SLICE = np.array([0, 0, 1, 1])
SPEED_MPS = 30e3 / 3600.0
TIMES_S = np.array([0.0, 0.5, 1.0, 1.5, 2.0])
SEED = 0


def path_gain(distance_m: np.ndarray) -> np.ndarray:
    """Pico path loss 44*log10(d) + 43.985 dB, d in meters."""
    pl_db = 44.0 * np.log10(np.maximum(distance_m, 1.0)) + 43.985
    return 10 ** (-pl_db / 10.0)


def make_trace(seed: int = SEED) -> dict:
    rng = np.random.default_rng(seed)
    # One Rayleigh power gain per user per time. Frozen for every option.
    fade = rng.exponential(1.0, size=(len(TIMES_S), len(D0_M)))
    distance = np.maximum(10.0, D0_M[None, :] - SPEED_MPS * TIMES_S[:, None])
    gain = path_gain(distance) * fade
    return {"distance_m": distance, "fade": fade, "gain": gain, "seed": seed}


TRACE = make_trace()


def bandwidths(k0: float, k1: float) -> np.ndarray:
    """Per-user bandwidth. Quanta are shares of the 100 MHz carrier."""
    k = np.array([k0, k1], dtype=float)
    out = np.zeros(len(SLICE))
    for s in (0, 1):
        members = SLICE == s
        n = int(members.sum())
        if n == 0:
            continue
        out[members] = (k[s] / N_QUANTA) * BW_HZ / n
    return out


def evaluate(power_w: float, k0: float, k1: float, trace: dict = TRACE) -> dict:
    """Score one allocation on the frozen trace. One NDT evaluation."""
    bw = bandwidths(k0, k1)
    rate = np.zeros_like(trace["gain"])
    latency = np.full_like(trace["gain"], np.inf)
    for i, b in enumerate(bw):
        if b <= 0.0 or power_w <= 0.0:
            continue
        snr = power_w * trace["gain"][:, i] / (N0 * b)
        rate[:, i] = b * np.log2(1.0 + snr)
        good = rate[:, i] > 0.0
        latency[good, i] = PACKET_BITS / rate[good, i]
    fail = (rate < R_MIN) | (latency > L_CAP)
    p_loss = float(np.mean(fail))
    finite = latency[np.isfinite(latency)]
    l_p95 = float(np.quantile(finite, 0.95)) if finite.size else math.inf
    energy = float(power_w)
    feasible = bool(p_loss == 0.0 and l_p95 <= L_CAP and math.isfinite(l_p95))
    loss_term = 0.0 if p_loss == 0.0 else 0.2 * (p_loss / P_REF)
    lat_term = 0.6 * (l_p95 / L_REF) if math.isfinite(l_p95) else 1e6
    objective = lat_term + 0.2 * (energy / E_REF) + loss_term
    return {
        "power_w": float(power_w),
        "k0": float(k0),
        "k1": float(k1),
        "feasible": feasible,
        "p_loss": p_loss,
        "l_p95_s": l_p95,
        "energy_w": energy,
        "J": float(objective),
        "min_rate_bps": float(np.min(rate)),
    }


def spectrum_pairs() -> list[tuple[int, int]]:
    pairs = []
    for k0 in range(N_QUANTA + 1):
        for k1 in range(N_QUANTA - k0 + 1):
            pairs.append((k0, k1))
    return pairs


# Written in this chat from the link budget, before the grid was scored.
# Far users are on slice 1, so a reasoned split gives them more quanta.
# The final B pick, before any NDT score, is the last of these.
B_PROPOSALS = [
    {"name": "B1 low power, equal split", "power_w": 0.10, "k0": 2, "k1": 2},
    {"name": "B2 max power, equal split", "power_w": 1.00, "k0": 2, "k1": 2},
    {"name": "B3 mid power, far slice favored", "power_w": 0.55, "k0": 1, "k1": 3},
    {"name": "B4 starved near slice", "power_w": 0.30, "k0": 0, "k1": 4},
    {"name": "B5 reasoned pick", "power_w": 0.80, "k0": 1, "k1": 3},
]


def run_a(trace: dict) -> tuple[list[dict], dict | None, int]:
    rows = []
    calls = 0
    best = None
    for power in P_LEVELS:
        for k0, k1 in spectrum_pairs():
            row = evaluate(float(power), k0, k1, trace)
            row["option"] = "A"
            rows.append(row)
            calls += 1
            if row["feasible"] and (best is None or row["J"] < best["J"]):
                best = row
    least_loss = min(rows, key=lambda row: (row["p_loss"], row["J"]))
    return rows, best, least_loss, calls


def run_b(trace: dict, proposals: list[dict]) -> tuple[list[dict], dict | None, int]:
    rows = []
    for proposal in proposals:
        row = evaluate(proposal["power_w"], proposal["k0"], proposal["k1"], trace)
        row["option"] = "B"
        row["name"] = proposal["name"]
        rows.append(row)
    feasible = [row for row in rows if row["feasible"]]
    # After the scores return, the model keeps the best feasible proposal.
    # If none is feasible, it keeps the proposal with the smallest loss.
    if feasible:
        chosen = min(feasible, key=lambda row: row["J"])
    else:
        chosen = min(rows, key=lambda row: (row["p_loss"], row["J"]))
    chosen = dict(chosen)
    chosen["chosen"] = True
    return rows, chosen, len(rows)


def run_c(trace: dict) -> tuple[dict, int]:
    """Specification written in this chat.

    Variables: power in [0.1, 1] W, and the far-slice quantum share.
    The near slice receives the remaining quanta. The share is continuous
    in [0, 4], so the solver is not the 75-point list.
    Objective: J on the high-fidelity NDT. Method: SLSQP from five starts.
    One confirmation evaluation is charged after the search.
    """
    calls = {"n": 0}

    def objective(x: np.ndarray) -> float:
        calls["n"] += 1
        return evaluate(float(x[0]), float(4.0 - x[1]), float(x[1]), trace)["J"]

    starts = [
        np.array([0.2, 2.0]),
        np.array([0.4, 2.5]),
        np.array([0.6, 3.0]),
        np.array([0.8, 3.5]),
        np.array([1.0, 3.0]),
    ]
    bounds = [(0.1, 1.0), (0.0, 4.0)]
    best_x = starts[0]
    best_j = math.inf
    for start in starts:
        result = minimize(objective, start, method="SLSQP", bounds=bounds, tol=1e-12)
        value = float(result.fun)
        if value < best_j:
            best_j = value
            best_x = result.x
    confirmed = evaluate(float(best_x[0]), float(4.0 - best_x[1]), float(best_x[1]), trace)
    calls["n"] += 1
    confirmed["option"] = "C"
    confirmed["ndt_calls"] = calls["n"]
    confirmed["name"] = "C solver confirmation"
    return confirmed, calls["n"]


def main() -> None:
    assert len(P_LEVELS) * len(spectrum_pairs()) == 75
    a_rows, a_best, a_least_loss, a_calls = run_a(TRACE)
    b_rows, b_chosen, b_calls = run_b(TRACE, B_PROPOSALS)
    c_row, c_calls = run_c(TRACE)
    # Full carrier at 1 W. Used by the session model after the scores.
    full_band = []
    for i in range(len(D0_M)):
        bw = np.zeros(len(D0_M))
        bw[i] = BW_HZ
        snr = 1.0 * TRACE["gain"][:, i] / (N0 * BW_HZ)
        rate = BW_HZ * np.log2(1.0 + snr)
        full_band.append({"user": i, "min_rate_bps": float(rate.min()), "rates_bps": rate.tolist()})

    def pack(row: dict | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        for key, value in list(out.items()):
            if isinstance(value, float) and not math.isfinite(value):
                out[key] = None
        return out

    summary = {
        "scenario": {
            "cell": "one 6G pico, 60 GHz, 100 m",
            "bandwidth_mhz": 100,
            "subcarrier_khz": 30,
            "resource_blocks": 273,
            "users": 4,
            "trace_seed": SEED,
            "times_s": TIMES_S.tolist(),
            "start_distance_m": D0_M.tolist(),
            "note": "One trace. Not the 50-run campaign.",
        },
        "A": {
            "ndt_calls": a_calls,
            "n_feasible": sum(r["feasible"] for r in a_rows),
            "best_feasible": pack(a_best),
            "least_loss": pack(a_least_loss),
        },
        "B": {
            "ndt_calls": b_calls,
            "a_priori_pick": "B5 reasoned pick",
            "proposals": [pack(r) for r in b_rows],
            "chosen_after_scores": pack(b_chosen),
        },
        "C": {"ndt_calls": c_calls, "confirmed": pack(c_row)},
        "full_band_at_1w": full_band,
        "session_model_after_scores": (
            "User 3 stays under 1 Mb/s at two times even with the whole carrier at 1 W. "
            "No allocation is feasible. A proves that in 75 calls. "
            "B's first pick was 0.80 W with quanta (1, 3). After the five scores, B keeps 0.55 W with quanta (1, 3). "
            "C spent 1586 calls and lowered power by starving the near slice. Stop. Do not prefer that point."
        ),
    }
    out = ROOT / "pico_s0_results.json"
    out.write_text(json.dumps(summary, indent=2) + "\n")

    labels = ["A least loss", "B after scores", "C confirmed"]
    rows_cmp = [a_least_loss, b_chosen, c_row]
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 3.4))
    axes[0].bar(labels, [r["p_loss"] for r in rows_cmp], color=["#1b4f72", "#c0392b", "#1e8449"])
    axes[0].set_ylabel("Fraction of samples under 1 Mb/s")
    axes[0].tick_params(axis="x", labelrotation=15)
    axes[1].bar(labels, [r["min_rate_bps"] / 1e6 for r in rows_cmp], color=["#1b4f72", "#c0392b", "#1e8449"])
    axes[1].axhline(1.0, color="#666666", ls="--", lw=0.8)
    axes[1].set_ylabel("Minimum rate (Mb/s)")
    axes[1].tick_params(axis="x", labelrotation=15)
    fig.suptitle("One 6G pico, one trace. No allocation meets 1 Mb/s.", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "pico_s0.pdf")
    fig.savefig(FIG / "pico_s0.png", dpi=160)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
