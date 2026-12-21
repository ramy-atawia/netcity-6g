#!/usr/bin/env python3
"""Where A, A+, B, and B+ match C, and where the joint test is still required.

Letter TBD cells are not written. Long horizons use one slot per day.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from twin.campaign import load_cfg, slot_sets
from twin.model import Twin

ROOT = Path(__file__).resolve().parent
FREEZE = ROOT / "campaign_freeze.json"
FIG = ROOT / "figures"

GREEN = "#1B7F4E"
AMBER = "#C47B2B"
SLATE = "#4C5C6B"
GREY = "#B4B4B4"
INK = "#1A1A1A"

# False accepts under 2%, and at most 10% of C's plans dropped.
ACCEPT_TOL = 0.02
REJECT_TOL = 0.10

REGIMES = [
    {
        "id": "deep_pocket",
        "label": "Deep pocket\n$5M cash",
        "seeds": 30,
        "patch": {"initial": {"cash": 5_000_000}},
        "note": "Day-0 cash covers every build and the frozen two-week operating bill.",
    },
    {
        "id": "easy_traffic",
        "label": "Light traffic\n~10 GB/month",
        "seeds": 30,
        "patch": {
            "demand": {
                "bytes_per_sub_day_start": 3.2e8,
                "bytes_per_sub_day_end": 5.0e8,
            }
        },
        "note": "About 10–15 GB per subscriber per month. The 0.85 demand cap is easy to clear.",
    },
    {
        "id": "as_frozen",
        "label": "Frozen city\n14 days",
        "seeds": 30,
        "patch": {},
        "note": "The letter freeze: $0.60 per month, two weeks, spectral efficiency capped at 2 bit/s/Hz.",
    },
    {
        "id": "open_se",
        "label": "Open cap\n8 bit/s/Hz",
        "seeds": 30,
        "patch": {"radio_knobs": {"se_cap_bps_hz": 8.0}},
        "note": "Same city, spectral efficiency allowed up to 8 bit/s/Hz so interference can change the rate.",
    },
    {
        "id": "revenue_saves",
        "label": "Revenue\n5 years, $30/mo",
        "seeds": 12,
        "patch": {
            "horizon_days": 1825,
            "slots_per_day": 1,
            "caps": {"e_max_j": 1.0e15},
            "prices": {"rho": 1.0, "rent_per_site_day": 8.0, "backhaul_per_site_day": 4.0},
            "churn": {"delta_m_scale": 0.4, "new_market_per_day": 0.15, "exit_per_day": 0.1},
            "candidates": {
                "macro": {"fixed_opex": 7.0},
                "small": {"fixed_opex": 2.0},
                "subthz": {"fixed_opex": 4.0},
            },
        },
        "note": "Five years, $1 per subscriber per day, site opex near the published annual figures. The 14-day energy cap is lifted. Churn is about 1.5% per month.",
    },
    {
        "id": "power_bill",
        "label": "Power bill\n5 years, 12 kW",
        "seeds": 12,
        "patch": {
            "horizon_days": 1825,
            "slots_per_day": 1,
            "caps": {"e_max_j": 1.0e15},
            "prices": {"rho": 0.05, "rent_per_site_day": 8.0, "backhaul_per_site_day": 4.0},
            "churn": {"delta_m_scale": 0.4, "new_market_per_day": 0.15, "exit_per_day": 0.1},
            "candidates": {
                "macro": {"fixed_opex": 7.0, "p0_w": 12000.0},
                "small": {"fixed_opex": 2.0, "p0_w": 200.0},
                "subthz": {"fixed_opex": 4.0, "p0_w": 80.0},
            },
        },
        "note": "Five years, about $1.50 per month, macro draw about 12 kW. The 14-day energy cap is lifted so the cash path, not the joule cap, decides solvency.",
    },
    {
        "id": "aodt_street",
        "label": "AODT street\n3.6 GHz, 43 dBm",
        "seeds": 30,
        "patch": {
            "candidates": {"macro": {"freq_ghz": 3.6, "p_max_w": 19.95}},
            "radio_knobs": {
                "pl_model": "umi",
                "min_link_m": 10.0,
                "h_bs_m": 2.5,
                "h_ut_m": 1.5,
                "los_d2_umi_m": 36.0,
                "sigma_los_db": 4.0,
                "sigma_nlos_db": 7.82,
            },
        },
        "note": (
            "Borrowed from NVIDIA Aerial Omniverse Digital Twin, not from its ray tracer. "
            "The gNB asset is 3.6 GHz, 43 dBm, 30 kHz subcarrier spacing, and FFT size 4096, "
            "with the panel 2.5 m above the radio and the user at 1.5 m. "
            "The optional 3GPP setting is UMi-Street Canyon: line-of-sight scale 36 m, "
            "minimum link 10 m, shadowing 4 dB on line-of-sight and 7.82 dB otherwise. "
            "Macro bandwidth stays 100 MHz, which is that numerology. "
            "Sub-THz keeps the exponent model. Ray count, bounces, and materials are not used."
        ),
    },
    {
        "id": "street_five_year",
        "label": "Street, 5 years\n25–46 GB, kW",
        "seeds": 12,
        "patch": {
            "horizon_days": 1825,
            "slots_per_day": 1,
            "caps": {"e_max_j": 1.0e15},
            "demand": {
                "bytes_per_sub_day_start": 25.0e9 / 30.0,
                "bytes_per_sub_day_end": 46.0e9 / 30.0,
            },
            "prices": {"rho": 1.0, "rent_per_site_day": 8.0, "backhaul_per_site_day": 4.0},
            "churn": {"delta_m_scale": 0.4, "new_market_per_day": 0.15, "exit_per_day": 0.1},
            "candidates": {
                "macro": {"freq_ghz": 3.6, "p_max_w": 19.95, "fixed_opex": 7.0, "p0_w": 3000.0},
                "small": {"fixed_opex": 2.0, "p0_w": 200.0},
                "subthz": {"fixed_opex": 4.0, "p0_w": 1100.0},
            },
            "radio_knobs": {
                "pl_model": "umi",
                "min_link_m": 10.0,
                "h_bs_m": 2.5,
                "h_ut_m": 1.5,
                "los_d2_umi_m": 36.0,
                "sigma_los_db": 4.0,
                "sigma_nlos_db": 7.82,
            },
        },
        "note": (
            "One case with the pieces that match a real plan. "
            "Radio is the Aerial street gNB: 3.6 GHz, 43 dBm, urban-micro path loss, panel at 2.5 m, user at 1.5 m. "
            "Traffic runs from 25 GB per subscriber per month to 46 GB, the Ericsson smartphone path from the end of 2026 to 2032. "
            "The account is five years at $1 per subscriber per day. "
            "Site draw is 3 kW on the macro, 200 W on a small cell, and 1.1 kW on sub-THz. "
            "The 14-day energy cap is lifted. Sub-THz propagation stays on the exponent model."
        ),
    },
]


def _merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    def merge(dst: dict, src: dict) -> None:
        for key, value in src.items():
            if isinstance(value, dict) and isinstance(dst.get(key), dict):
                merge(dst[key], value)
            else:
                dst[key] = copy.deepcopy(value)
    merge(out, patch)
    return out


def _row(mask: np.ndarray, q: np.ndarray, cash_ok: np.ndarray, q_min: float, joint: np.ndarray) -> dict:
    n = int(mask.sum())
    n_c = int(joint.sum())
    if n == 0:
        false_cash = None
        false_demand = None
    else:
        false_cash = float((mask & ~cash_ok).sum() / n)
        false_demand = float((mask & (q < q_min)).sum() / n)
    false_reject = float((joint & ~mask).sum() / n_c) if n_c else None
    return {
        "n_accepted": n,
        "false_accept_cash": false_cash,
        "false_accept_demand": false_demand,
        "false_reject_of_C": false_reject,
    }


def _good(name: str, row: dict) -> bool:
    if row["n_accepted"] == 0 or row["false_reject_of_C"] is None:
        return False
    if row["false_reject_of_C"] > REJECT_TOL:
        return False
    if name in ("A", "A+"):
        return row["false_accept_cash"] is not None and row["false_accept_cash"] <= ACCEPT_TOL
    if name in ("B", "B+"):
        return row["false_accept_demand"] is not None and row["false_accept_demand"] <= ACCEPT_TOL
    return True


def run_regime(base: dict, spec: dict, seed_base: int) -> dict:
    cfg = _merge(base, spec["patch"])
    cfg["scenario"] = spec["id"]
    twin = Twin(cfg)
    q_min = float(cfg["caps"]["q_min"])
    names = ("A", "A+", "B", "B+", "C")
    totals = {name: {"n": 0, "fa_cash": 0, "fa_dem": 0, "fr": 0, "n_c": 0} for name in names}
    for i in range(int(spec["seeds"])):
        high = twin.evaluate(seed_base + i, "slot")
        sets = slot_sets(high)
        q = high["q_mean"]
        cash_ok = high["cash_ok"]
        joint = sets["C"]
        for name in names:
            row = _row(sets[name], q, cash_ok, q_min, joint)
            totals[name]["n"] += row["n_accepted"]
            totals[name]["n_c"] += int(joint.sum())
            if row["n_accepted"]:
                totals[name]["fa_cash"] += int((sets[name] & ~cash_ok).sum())
                totals[name]["fa_dem"] += int((sets[name] & (q < q_min)).sum())
            if int(joint.sum()):
                totals[name]["fr"] += int((joint & ~sets[name]).sum())
        print(f"  {spec['id']} seed {seed_base + i}", flush=True)
    packed = {}
    for name in names:
        n = totals[name]["n"]
        n_c = totals[name]["n_c"]
        packed[name] = {
            "n_accepted": n,
            "false_accept_cash": (totals[name]["fa_cash"] / n) if n else None,
            "false_accept_demand": (totals[name]["fa_dem"] / n) if n else None,
            "false_reject_of_C": (totals[name]["fr"] / n_c) if n_c else None,
        }
        packed[name]["good_enough"] = _good(name, packed[name])
    return {
        "id": spec["id"],
        "label": spec["label"].replace("\n", " "),
        "note": spec["note"],
        "seeds": spec["seeds"],
        "horizon_days": int(cfg["horizon_days"]),
        "slots_per_day": int(cfg["slots_per_day"]),
        "conditions": packed,
    }


SHORT = {
    "deep_pocket": "Deep pocket",
    "easy_traffic": "Light traffic",
    "as_frozen": "Frozen city",
    "open_se": "Open cap",
    "revenue_saves": "Five-year revenue",
    "power_bill": "Five-year power",
    "aodt_street": "AODT street",
    "street_five_year": "Street, five years",
}
CHECKS = ["A", "A+", "B", "B+", "C"]
MISS_HEADER = ["A\ncash", "A+\ncash", "B\ndemand", "B+\ndemand", "C"]
DANGER_KEY = {
    "A": "false_accept_cash",
    "A+": "false_accept_cash",
    "B": "false_accept_demand",
    "B+": "false_accept_demand",
    "C": "false_accept_cash",
}


def _pct(row: dict, name: str, key: str) -> float:
    value = row["conditions"][name][key]
    return 0.0 if value is None else 100.0 * value


def _tone(value: float, tol: float) -> tuple[float, float, float]:
    if value <= tol:
        span = value / tol if tol else 0.0
        return (0.90 - 0.18 * span, 0.95 - 0.08 * span, 0.90)
    span = min(1.0, (value - tol) / max(100.0 - tol, 1.0))
    return (0.78 + 0.16 * span, 0.48 - 0.28 * span, 0.16)


def _grid(ax, matrix: np.ndarray, row_labels: list[str], col_labels: list[str], tol: float | None, title: str, fmt) -> None:
    ax.set_xlim(0, matrix.shape[1])
    ax.set_ylim(matrix.shape[0], 0)
    ax.set_xticks([i + 0.5 for i in range(matrix.shape[1])])
    ax.set_xticklabels(col_labels)
    ax.set_yticks([i + 0.5 for i in range(matrix.shape[0])])
    ax.set_yticklabels(row_labels)
    ax.tick_params(length=0)
    ax.set_title(title, loc="left", pad=8)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for r in range(matrix.shape[0]):
        for c in range(matrix.shape[1]):
            value = float(matrix[r, c])
            color = _tone(value, tol) if tol is not None else (0.93, 0.94, 0.95)
            ax.add_patch(plt.Rectangle((c, r), 1, 1, facecolor=color, edgecolor="white", linewidth=2))
            ax.text(c + 0.5, r + 0.5, fmt(value), ha="center", va="center", fontsize=11, color=INK)


def draw(rows: list[dict], path: Path) -> None:
    plt.rcParams.update(
        {
            "font.size": 11,
            "axes.titlesize": 13,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
        }
    )
    labels = [f"{SHORT.get(row['id'], row['label'])}  ·  {row['seeds']} seeds" for row in rows]
    misses = np.array([[_pct(row, name, DANGER_KEY[name]) for name in CHECKS] for row in rows])
    drops = np.array([[_pct(row, name, "false_reject_of_C") for name in CHECKS] for row in rows])
    counts = np.array([[row["conditions"][name]["n_accepted"] for name in CHECKS] for row in rows], dtype=float)

    fig, axes = plt.subplots(1, 2, figsize=(12.4, 6.6))
    _grid(axes[0], misses, labels, MISS_HEADER, 2.0, "Miss on the audit this check leaves out (%)", lambda v: f"{v:.1f}")
    _grid(axes[1], drops, labels, CHECKS, 10.0, "Plans kept by C that this check drops (%)", lambda v: f"{v:.1f}")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    fig.savefig(path.with_suffix(".pdf"))
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8.6, 6.6))
    _grid(ax, counts, labels, CHECKS, None, "Plans accepted, summed over seeds", lambda v: f"{int(v):,}")
    fig.tight_layout()
    counts_path = path.with_name("scenario_counts.png")
    fig.savefig(counts_path, dpi=160)
    fig.savefig(counts_path.with_suffix(".pdf"))
    plt.close(fig)
    draw_lines(rows, path.with_name("scenario_lines.png"))


LINE_COLOR = {"A": GREY, "A+": AMBER, "B": "#8AA0B2", "B+": SLATE}
LINE_MARK = {"A": "o", "A+": "s", "B": "D", "B+": "^"}


def draw_lines(rows: list[dict], path: Path) -> None:
    labels = [SHORT.get(row["id"], row["label"]) for row in rows]
    x = np.arange(len(rows))
    fig, axes = plt.subplots(2, 1, figsize=(11.2, 7.2), sharex=True)
    series = (
        (axes[0], "danger", 2.0, "Miss on the audit this check leaves out"),
        (axes[1], "drop", 10.0, "Plans kept by C that this check drops"),
    )
    for ax, kind, tol, title in series:
        for name in ("A", "A+", "B", "B+"):
            if kind == "danger":
                ys = [_pct(row, name, DANGER_KEY[name]) for row in rows]
            else:
                ys = [_pct(row, name, "false_reject_of_C") for row in rows]
            ax.plot(
                x,
                ys,
                color=LINE_COLOR[name],
                marker=LINE_MARK[name],
                linewidth=2.0,
                markersize=7,
                label=name,
            )
        ax.axhline(tol, color=GREEN, linestyle="--", linewidth=1.0)
        ax.set_ylabel("Percent")
        ax.set_title(title, loc="left")
        ax.set_ylim(-3, 105)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    axes[1].legend(frameon=False, ncol=4, loc="upper left")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels, rotation=25, ha="right")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    fig.savefig(path.with_suffix(".pdf"))
    plt.close(fig)


def draw_clouds(path: Path, seed_base: int) -> None:
    """One seed per scenario. Green plans pass the joint test."""
    freeze = json.loads(FREEZE.read_text())
    base = load_cfg(FREEZE, "S1_short_list")
    fig, axes = plt.subplots(2, 4, figsize=(14.6, 7.4))
    for ax, spec in zip(axes.ravel(), REGIMES):
        cfg = _merge(base, spec["patch"])
        twin = Twin(cfg)
        q_parts = []
        cash_parts = []
        joint_parts = []
        # A single seed can accept nothing. Keep the first seed, then add seeds until C accepts some.
        for i in range(int(spec["seeds"])):
            high = twin.evaluate(seed_base + i, "slot")
            sets = slot_sets(high)
            q_parts.append(high["q_mean"])
            cash_parts.append(high["k_min"] / 1000.0)
            joint_parts.append(sets["C"])
            if int(np.concatenate(joint_parts).sum()) > 0 and i >= 1:
                break
        q = np.concatenate(q_parts)
        cash = np.concatenate(cash_parts)
        joint = np.concatenate(joint_parts)
        rest = ~joint
        if int(rest.sum()) > 900:
            rng = np.random.default_rng(0)
            keep = rng.choice(np.flatnonzero(rest), size=900, replace=False)
            rest_q, rest_cash = q[keep], cash[keep]
        else:
            rest_q, rest_cash = q[rest], cash[rest]
        ax.scatter(rest_q, rest_cash, s=8, c=GREY, alpha=0.35, linewidths=0, rasterized=True)
        ax.scatter(
            q[joint],
            cash[joint],
            s=28,
            c=GREEN,
            alpha=0.9,
            linewidths=0.4,
            edgecolors="white",
            zorder=3,
            rasterized=True,
            label="C accepts",
        )
        ax.axvline(float(cfg["caps"]["q_min"]), color=GREEN, linestyle="--", linewidth=0.8)
        ax.axhline(0.0, color=INK, linewidth=0.6)
        ax.set_title(SHORT.get(spec["id"], spec["id"]), loc="left", fontsize=11)
        ax.set_xlim(0, 1.02)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        print(spec["id"], "cloud", int(joint.sum()), "/", len(q), flush=True)
    for ax in axes[1, :]:
        ax.set_xlabel("Served demand")
    for ax in axes[:, 0]:
        ax.set_ylabel("Minimum cash ($000)")
    axes[0, 0].legend(frameon=False, loc="lower left", markerscale=1.6)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    fig.savefig(path.with_suffix(".pdf"))
    plt.close(fig)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=None)
    args = parser.parse_args()
    freeze = json.loads(FREEZE.read_text())
    base = load_cfg(FREEZE, "S1_short_list")
    dest = ROOT / "pinned_runs" / "regimes_S1.json"
    chosen = [spec for spec in REGIMES if args.only is None or spec["id"] in args.only]
    fresh = {row["id"]: row for row in (json.loads(dest.read_text())["regimes"] if dest.exists() and args.only else [])}
    for spec in chosen:
        print(spec["id"], flush=True)
        fresh[spec["id"]] = run_regime(base, spec, int(freeze["seed_base"]))
    rows = [fresh[spec["id"]] for spec in REGIMES]
    out = {
        "tolerances": {
            "false_accept_max": ACCEPT_TOL,
            "false_reject_of_C_max": REJECT_TOL,
            "good_enough": "A and A+ are judged on cash misses. B and B+ are judged on demand misses. Each must also keep at least 90% of the plans C accepts.",
        },
        "regimes": rows,
    }
    dest = ROOT / "pinned_runs" / "regimes_S1.json"
    dest.write_text(json.dumps(out, indent=2))
    draw(rows, FIG / "where_c_is_needed.png")
    for row in rows:
        bits = []
        for name in ("A", "A+", "B", "B+"):
            mark = "enough" if row["conditions"][name]["good_enough"] else "C needed"
            bits.append(f"{name}:{mark}")
        print(row["id"], " | ".join(bits), flush=True)


if __name__ == "__main__":
    main()
